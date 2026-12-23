"""Controlled natural-language → strategy compiler for Ordiva v1.2.

Only the Host owns an endpoint or credential.  The deterministic compiler is
always available and is labelled ``sim-llm``.  A real OpenAI-compatible call is
an explicit Host action; failures are reported as failures and never silently
fall back to the simulator.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import re
import time
from typing import Any
from urllib import error as urlerror
from urllib import parse as urlparse
from urllib import request as urlrequest
import uuid

from . import dsl
from .defs import RULES_VERSION, T2_DEFS
from .engine import GameError
from .presets import collector_card


MODEL_PROMPT_VERSION = "ordiva-model-prompt-v1"
SIMULATED_MODEL = "ordiva-rules-parser-1"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_goal(text: str) -> dict[str, Any]:
    """Extract the two operational parameters of the tutorial from Chinese.

    This is intentionally conservative: it understands the practice goal's
    numeric delivery threshold and the empty-source return clause, not general
    Chinese.  Unsupported prose fails instead of guessing.
    """
    goal = " ".join(str(text or "").split())
    if not goal:
        raise GameError("llm-bad-goal", "请描述目标，例如：有30就交回生产点，来源空了时有货也先回来。")
    nums = [int(x) for x in re.findall(r"(?<![0-9.])(\d{1,4})(?!\s*(?:%|个点|点物资))", goal)]
    if not nums:
        raise GameError("llm-bad-goal", "目标中没有可识别的整数交付阈值。")
    threshold = nums[0]
    if threshold <= 0 or threshold > 500:
        raise GameError("llm-bad-goal", "交付阈值必须在 1–500 内。")
    if not re.search(r"(交回|交付|运回|回运|送回|交到|存回|deliver|return)", goal, re.I):
        raise GameError("llm-bad-goal", "目标没有说明要把携带的 credit 交回生产点。")
    if not re.search(r"(采集|采集点|来源|收集|取货|收集货|收 credit|收集物资|gather|collect|source)", goal, re.I):
        raise GameError("llm-bad-goal", "目标没有说明从来源采集。")
    empty_return = bool(re.search(
        r"(来源|采集点|来源处|来源点).{0,8}(空|耗尽|没货|无货|没了|缺货)|"
        r"(空|耗尽|没货|无货|没了|缺货).{0,6}(时|后)?.{0,10}(回来|回生产点|返回|回程|先回)|"
        r"empty.{0,12}(return|come back)", goal, re.I))
    if not empty_return:
        raise GameError("llm-bad-goal", "目标没有说明来源耗尽时是否允许带着现有货物返回。")
    return {"threshold": threshold, "empty_return": True, "reserve": 0, "goal": goal}


def _log(engine: Any, record: dict[str, Any]) -> None:
    engine.world.setdefault("llm_records", []).append(record)
    # Keep the durable ledger bounded while retaining the newest diagnostic.
    if len(engine.world["llm_records"]) > 300:
        engine.world["llm_records"] = engine.world["llm_records"][-300:]


def compile_simulated(engine: Any, goal: str, *, player: str = "owner") -> dict[str, Any]:
    plan = parse_goal(goal)
    raw = collector_card(plan["threshold"], empty_return=plan["empty_return"], reserve=plan["reserve"],
                         card_id=f"llm.collector.{plan['threshold']}", name=f"回运阈值 {plan['threshold']}",
                         source="sim-llm", nl=plan["goal"])
    card = dsl.validate_card(raw)
    return {"plan": plan, "card": card, "usage": {"prompt_tokens": 0, "completion_tokens": 0}, "raw_response": None}


def _extract_json(text: str) -> dict[str, Any]:
    t = str(text or "").strip()
    if t.startswith("```"):
        t = re.sub(r"^```(?:json)?\s*", "", t)
        t = re.sub(r"\s*```$", "", t)
    candidates = [t]
    a, b = t.find("{"), t.rfind("}")
    if a >= 0 and b > a:
        candidates.append(t[a:b + 1])
    for candidate in candidates:
        try:
            value = json.loads(candidate)
            if isinstance(value, dict):
                return value
        except Exception:
            pass
    raise GameError("llm-bad-json", "模型响应不是可解析的 JSON；没有扣款或装载。")


def _user_prompt(goal: str) -> str:
    return (
        "你是 Ordiva 的 T2 策略编译器。把玩家目标变成一个 JSON 对象，且只输出 JSON。\n"
        "输出格式: {\"threshold\": 整数 1..500, \"empty_return\": true|false, "
        "\"reserve\": 0..500, \"explanation\": \"简短中文\"}。\n"
        "你只提取参数，不输出可执行代码。规则版本 " + RULES_VERSION + "。\n"
        "玩家目标: " + goal
    )


class HostModelClient:
    """Small, dependency-free OpenAI-compatible Host client.

    The API key lives only in this instance's private attribute.  It is not
    serialised by any method in this module; callers store only sanitised
    metadata.
    """

    def __init__(self, *, endpoint: str, api_key: str, model: str, timeout: float = 15.0):
        self._endpoint = self._safe_url(endpoint)
        self._api_key = str(api_key or "")
        self._model = str(model or "").strip()
        self._timeout = max(1.0, min(float(timeout or 15.0), 120.0))
        if not self._api_key:
            raise GameError("model-no-key", "Host 尚未配置模型密钥。")
        if not self._model:
            raise GameError("model-no-model", "Host 尚未选择模型。")

    @staticmethod
    def _safe_url(endpoint: str) -> str:
        u = str(endpoint or "").strip().rstrip("/")
        p = urlparse.urlparse(u)
        if p.scheme not in ("http", "https") or not p.netloc or p.username or p.password:
            raise GameError("model-bad-endpoint", "端点必须是 http(s) URL，且不能包含用户名或密码。")
        return u

    @property
    def public_config(self) -> dict[str, Any]:
        p = urlparse.urlparse(self._endpoint)
        return {"endpoint_origin": f"{p.scheme}://{p.netloc}", "model": self._model,
                "timeout": self._timeout, "credential": "configured-not-exported"}

    def _call(self, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        url = path if path.startswith(("http://", "https://")) else self._endpoint + path
        headers = {"Authorization": "Bearer " + self._api_key, "Content-Type": "application/json",
                   "Accept": "application/json", "User-Agent": "Ordiva-Host/1.2"}
        data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urlrequest.Request(url, data=data, headers=headers, method="GET" if data is None else "POST")
        try:
            with urlrequest.urlopen(req, timeout=self._timeout) as resp:
                raw = resp.read(3_000_000)
                return json.loads(raw.decode("utf-8"))
        except urlerror.HTTPError as exc:
            # Response bodies can echo credentials; expose only a bounded code.
            raise GameError("model-http", f"真实模型端点返回 HTTP {int(exc.code)}；未切换模拟，也未执行策略。") from None
        except urlerror.URLError:
            raise GameError("model-unreachable", "真实模型端点不可达或超时；未切换模拟，也未执行策略。") from None
        except TimeoutError:
            raise GameError("model-timeout", "真实模型请求超时；未切换模拟，也未执行策略。") from None
        except (ValueError, UnicodeError):
            raise GameError("model-bad-response", "真实模型端点返回非 JSON；未切换模拟，也未执行策略。") from None

    def check(self) -> dict[str, Any]:
        base = self._endpoint
        if base.endswith("/chat/completions"):
            base = base[: -len("/chat/completions")]
        # Pass one complete URL to _call.  Its contract is either a complete
        # http(s) URL or a path relative to the configured endpoint.
        obj = self._call(base + "/models")
        data = obj.get("data", []) if isinstance(obj, dict) else []
        if not isinstance(data, list):
            raise GameError("model-bad-response", "真实模型端点的 /models 响应缺少 data 数组。")
        names = [x.get("id") for x in data if isinstance(x, dict) and isinstance(x.get("id"), str)]
        listed = self._model in names
        # A successful model-list request proves only reachability and listing.
        # It does not call the completion route and cannot verify generation.
        return {"connected": listed, "endpoint_reachable": True, "model_listed": listed,
                "configured_model_listed": listed, "generation_verified": False,
                "models_seen": len(names), "checked_at": _now()}

    def complete(self, goal: str) -> dict[str, Any]:
        # Accept either a base URL (…/v1) or a full …/chat/completions endpoint.
        url = self._endpoint if self._endpoint.endswith("/chat/completions") else self._endpoint + "/chat/completions"
        payload = {"model": self._model, "temperature": 0, "max_tokens": 500,
                   "messages": [{"role": "system", "content": "只输出一个 JSON 对象。禁止 Markdown、代码块和额外字段。"},
                                {"role": "user", "content": _user_prompt(goal)}]}
        # _call appends; call the complete URL directly here to avoid path guessing.
        headers = {"Authorization": "Bearer " + self._api_key, "Content-Type": "application/json",
                   "Accept": "application/json", "User-Agent": "Ordiva-Host/1.2"}
        req = urlrequest.Request(url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                 headers=headers, method="POST")
        try:
            with urlrequest.urlopen(req, timeout=self._timeout) as resp:
                obj = json.loads(resp.read(3_000_000).decode("utf-8"))
        except urlerror.HTTPError as exc:
            raise GameError("model-http", f"真实模型端点返回 HTTP {int(exc.code)}；未切换模拟，也未执行策略。") from None
        except urlerror.URLError:
            raise GameError("model-unreachable", "真实模型端点不可达或超时；未切换模拟，也未执行策略。") from None
        except TimeoutError:
            raise GameError("model-timeout", "真实模型请求超时；未切换模拟，也未执行策略。") from None
        except (ValueError, UnicodeError):
            raise GameError("model-bad-response", "真实模型端点返回非 JSON；未切换模拟，也未执行策略。") from None
        try:
            content = obj["choices"][0]["message"]["content"]
            if not isinstance(content, str):
                raise ValueError
        except Exception:
            raise GameError("model-bad-response", "真实模型响应缺少 choices[0].message.content。") from None
        usage = obj.get("usage") if isinstance(obj.get("usage"), dict) else {}
        return {"content": content, "usage": {"prompt_tokens": int(usage.get("prompt_tokens", 0) or 0),
                                               "completion_tokens": int(usage.get("completion_tokens", 0) or 0)},
                "response_model": str(obj.get("model", self._model))[:100], "raw_response": content}


def model_plan_key(mode: str, model: str, goal: str, *, endpoint: str = "", player: str = "",
                   capability: str = "gather") -> str:
    normalized = " ".join(goal.split())
    material = "|".join([MODEL_PROMPT_VERSION, RULES_VERSION, dsl.DSL_VERSION, mode, model,
                         endpoint, player, capability, normalized])
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def generate_and_load(engine: Any, *, goal: str, mode: str = "sim", client: HostModelClient | None = None,
                       player: str = "owner", entity_id: str = "u.1", authorize_real: bool = False,
                       actor: str = "owner") -> dict[str, Any]:
    """Preview → plain-LLM validation → paid generation → paid execution.

    Cache hits are recorded and never charged.  All failures before commit leave
    Host quota, world credit and the installed card unchanged.
    """
    goal = " ".join(str(goal or "").split())
    if mode not in ("sim", "real"):
        raise GameError("model-bad-mode", "模式只能是 sim 或 real。")
    if mode == "real" and (not authorize_real or client is None):
        raise GameError("model-needs-authorization", "真实模型请求须由 Host 明确授权并配置端点；未切换模拟。")
    record: dict[str, Any] = {"id": "llm." + uuid.uuid4().hex[:10], "time": _now(), "player": player,
                              "mode": "sim-llm" if mode == "sim" else "host-llm", "goal": goal,
                              "rules_version": RULES_VERSION, "dsl_version": dsl.DSL_VERSION,
                              "model": SIMULATED_MODEL if mode == "sim" else client._model,  # noqa: SLF001
                              "source": "ordiva-rules-parser" if mode == "sim" else "host-configured",
                              "cached": False, "status": "started", "cost_host": 0, "execution": None}
    endpoint = client._endpoint if mode == "real" and client is not None else "sim:rules"  # noqa: SLF001
    record["endpoint_sha256"] = hashlib.sha256(endpoint.encode("utf-8")).hexdigest()[:16]
    unit = engine.world.get("units", {}).get(entity_id)
    t3 = engine.world.get("t3s", {}).get(entity_id)
    target = unit or t3
    # Resolve the actual subject before consulting the cache.  A cached
    # collector program is useful only to a live, owned gathering T2; it must
    # never turn a hit into permission to install it on a raider or wall.
    if target is None or target.get("owner") != player or (unit is not None and not target.get("alive")):
        record.update({"status": "rejected", "code": "model-bad-entity",
                       "error": "生成前校验失败：只能把 T2 卡装到自己的存活单位。"})
        _log(engine, record)
        raise GameError("model-bad-entity", record["error"])
    if t3 is not None and (not t3.get("active", True) or t3.get("disabled")):
        record.update({"status": "rejected", "code": "t3-disabled",
                       "error": "生成前校验失败：失能 T3 不能装载新卡。"})
        _log(engine, record)
        raise GameError("t3-disabled", record["error"])
    if t3 is not None or not T2_DEFS.get(str(unit.get("kind", "")), {}).get("can_gather"):
        record.update({"status": "rejected", "code": "model-no-gather",
                       "error": "该目标不具备采集能力，不能生成或装载采集策略卡。"})
        _log(engine, record)
        raise GameError("model-no-gather", record["error"])
    capability = "gather"
    cache_key = model_plan_key(mode, record["model"], goal, endpoint=endpoint, player=player,
                               capability=capability)
    # Snapshot before even a cache lookup can create the cache dictionary.
    before = deepcopy(engine.world)
    cache = engine.world.setdefault("llm_cache", {})
    cached = cache.get(cache_key)
    cache_ok = bool(
        cached and cached.get("mode") == record["mode"]
        and cached.get("rules_version") == RULES_VERSION
        and cached.get("dsl_version") == dsl.DSL_VERSION
        and cached.get("model") == record["model"]
        and cached.get("endpoint") == endpoint
        and cached.get("player") == player
        and cached.get("capability") == capability
        and isinstance(cached.get("card"), dict)
    )
    if cache_ok:
        try:
            cached_card = dsl.validate_card(deepcopy(cached["card"]))
            cache_ok = (cached_card == cached["card"]
                        and engine.get_card(cached["card"]["id"], cached["card"]["version"]) == cached["card"])
        except (GameError, KeyError, TypeError, ValueError):
            cache_ok = False
    if cache_ok:
        record.update({"cached": True, "status": "cache-hit", "card_id": cached["card"]["id"],
                       "card_version": cached["card"]["version"], "usage": {"prompt_tokens": 0, "completion_tokens": 0}})
        try:
            loaded = engine.load_card(entity_id, cached["card"]["id"], cached["card"]["version"])
        except GameError as exc:
            record.update({"status": "load-failed", "error": exc.message, "code": exc.code})
            _log(engine, deepcopy(record))
            raise
        record["execution"] = loaded
        _log(engine, deepcopy(record))
        return {"record": deepcopy(record), "card": deepcopy(cached["card"]), "load": loaded, "cached": True}

    quota = int(engine.world["hosts"].get(player, {}).get("quota", 0))
    # Both the generation and the immediately following load are paid up
    # front.  Checking their sum before any request is what prevents a paid
    # generation from getting stranded on a failed load.
    if quota < 2:
        record.update({"status": "rejected", "code": "insufficient-host-quota",
                       "error": f"Host 额度须同时覆盖生成 1 与装载 1；当前 {quota}，未调用模型。"})
        _log(engine, record)
        raise GameError("insufficient-host-quota", record["error"])
    # Card issuance/storage, the generation charge, the cache entry and the
    # following load are one paid transaction.  An error at any boundary must
    # not leave a charged Host or an uninstalled private card behind.
    try:
        if mode == "sim":
            result = compile_simulated(engine, goal, player=player)
            if result["card"]["scope"] != ("T3" if t3 is not None else "T2"):
                raise GameError("wrong-scope", "该目标生成 T2 采集卡，只能装载到 T2 单位。")
        else:
            answer = client.complete(goal)  # type: ignore[union-attr]
            record["raw_response"] = answer.get("raw_response")
            record["response_model"] = answer.get("response_model")
            parameters = _extract_json(answer["content"])
            threshold = parameters.get("threshold")
            empty_return = parameters.get("empty_return")
            reserve = parameters.get("reserve", 0)
            explanation = str(parameters.get("explanation", ""))[:300]
            if isinstance(threshold, bool) or not isinstance(threshold, int) or not 1 <= threshold <= 500:
                raise GameError("llm-invalid-parameter", "模型 threshold 必须是 1–500 的整数。")
            if not isinstance(empty_return, bool):
                raise GameError("llm-invalid-parameter", "模型 empty_return 必须是布尔值。")
            if isinstance(reserve, bool) or not isinstance(reserve, int) or not 0 <= reserve <= 500:
                raise GameError("llm-invalid-parameter", "模型 reserve 必须是 0–500 的整数。")
            raw = collector_card(threshold, empty_return=empty_return, reserve=reserve,
                                 card_id=f"llm.collector.{threshold}", name=f"回运阈值 {threshold}",
                                 source="host-llm", nl=goal)
            card = dsl.validate_card(raw)
            if t3 is not None:
                raise GameError("wrong-scope", "该目标生成 T2 采集卡，只能装载到 T2 单位。")
            result = {"plan": {"threshold": threshold, "empty_return": empty_return, "reserve": reserve,
                               "goal": goal, "explanation": explanation},
                      "card": card, "usage": answer.get("usage", {"prompt_tokens": 0, "completion_tokens": 0})}
        usage = result.get("usage", {})
        record["usage"] = {"prompt_tokens": int(usage.get("prompt_tokens", 0) or 0),
                           "completion_tokens": int(usage.get("completion_tokens", 0) or 0)}
        record["plan"] = deepcopy(result["plan"])
        # The raw model content is recorded only after it passed validation.
        stored = engine.store_card(result["card"], owner=player)
        engine._spend_host(player, 1, "model-generation", card_id=stored["id"])  # noqa: SLF001
        record["cost_host"] = 1
        record.update({"status": "generated", "card_id": stored["id"], "card_version": stored["version"]})
        cache[cache_key] = {"mode": record["mode"], "rules_version": RULES_VERSION,
                            "dsl_version": dsl.DSL_VERSION, "model": record["model"],
                             "endpoint": endpoint, "player": player, "capability": capability, "goal": goal,
                            "card": deepcopy(stored), "created_at": _now()}
        # Persist the generated card id so the subsequent load is explicit.
        engine.world.setdefault("llm_generated", []).append({"id": record["id"], "card_id": stored["id"],
                                                             "card_version": stored["version"], "source": stored["source"]})
        loaded = engine.load_card(entity_id, stored["id"], stored["version"])
        record["execution"] = loaded
        _log(engine, deepcopy(record))
        return {"record": deepcopy(record), "card": deepcopy(stored), "load": loaded, "cached": False}
    except GameError as exc:
        engine.world = before
        record.update({"status": "failed", "code": exc.code, "error": exc.message})
        _log(engine, deepcopy(record))
        raise
    except Exception:
        engine.world = before
        record.update({"status": "failed", "code": "model-unexpected", "error": "模型流程发生未预期错误；未静默切换模拟。"})
        _log(engine, deepcopy(record))
        raise GameError("model-unexpected", record["error"]) from None


__all__ = ["HostModelClient", "parse_goal", "compile_simulated", "generate_and_load", "model_plan_key"]
