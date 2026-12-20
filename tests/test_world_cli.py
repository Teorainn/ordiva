import io
import json
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import unittest
import uuid

from tests import workspace_tmpdir
from ordiva.cli import main
from ordiva.core.template import load_template_file
from ordiva.core.world import load_world_data


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
TEMPLATE = EXAMPLES / "defense.template.json"
DATA = EXAMPLES / "defense.data.json"


def invoke(*argv):
    stdout = io.StringIO()
    stderr = io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        try:
            code = main(list(argv))
        except SystemExit as exc:
            code = 0 if exc.code is None else int(exc.code)
    return code, stdout.getvalue(), stderr.getvalue()


class WorldCliTests(unittest.TestCase):
    def initialize(self, folder, name="CLI world"):
        path = folder / "world.data.json"
        code, out, err = invoke("world", "init", str(TEMPLATE), str(path), "--name", name)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Entities: 268", out)
        return path

    def test_validate_reports_template_without_creating_a_world(self):
        with workspace_tmpdir() as folder:
            before = TEMPLATE.read_bytes()
            code, out, err = invoke("world", "validate", str(TEMPLATE), "--json")
            self.assertEqual((code, err), (0, ""))
            payload = json.loads(out)
            self.assertEqual(payload["id"], "frontier-v1")
            self.assertEqual(payload["digest"], load_template_file(TEMPLATE).digest)
            self.assertEqual(list(payload["entity_types"]), ["t4v", "t3v", "t4", "t3"])
            self.assertIn("set_negentropy", payload["entity_types"]["t4v"]["rules"])
            self.assertEqual(TEMPLATE.read_bytes(), before)
            self.assertEqual(list(folder.iterdir()), [])
            code, out, err = invoke("world", "validate", str(TEMPLATE))
            self.assertEqual((code, err), (0, ""))
            self.assertIn("Template OK", out)
            self.assertIn("No world was initialized", out)

    def test_init_writes_only_data_with_real_ids_and_refuses_overwrite(self):
        with workspace_tmpdir() as folder:
            template_before = TEMPLATE.read_bytes()
            path = self.initialize(folder, name="Named World")
            template_after = TEMPLATE.read_bytes()
            self.assertEqual(template_before, template_after)
            self.assertEqual([p.name for p in folder.iterdir()], ["world.data.json"])
            data = load_world_data(path)
            self.assertEqual(data.name, "Named World")
            self.assertEqual(len(data.entities), 268)
            self.assertEqual(len({uuid.UUID(entity_id) for entity_id in data.entities}), 268)
            self.assertEqual(data.template_digest, load_template_file(TEMPLATE).digest)
            original = path.read_bytes()
            code, out, err = invoke("world", "init", str(TEMPLATE), str(path))
            self.assertEqual(code, 2)
            self.assertIn("refusing to replace", err)
            self.assertEqual(path.read_bytes(), original)
            code, out, err = invoke("world", "init", str(TEMPLATE), str(path), "--force", "--json")
            self.assertEqual((code, err), (0, ""))
            payload = json.loads(out)
            self.assertEqual(payload["entities"], 268)
            self.assertEqual(payload["by_type"], {"t4v": 1, "t4": 1, "t3v": 265, "t3": 1})
            replaced = load_world_data(path)
            self.assertEqual(len(replaced.entities), 268)
            # A fresh game gets fresh identities, even though the blueprint is identical.
            self.assertNotEqual(replaced.root_id, data.root_id)

    def test_init_refuses_to_overwrite_its_own_template(self):
        code, out, err = invoke("world", "init", str(TEMPLATE), str(TEMPLATE), "--force")
        self.assertEqual(code, 2)
        self.assertIn("refusing to overwrite the template", err)
        self.assertEqual(load_template_file(TEMPLATE).id, "frontier-v1")

    def test_show_text_entity_and_json_are_inspection_only(self):
        with workspace_tmpdir() as folder:
            path = self.initialize(folder)
            before = path.read_bytes()
            code, out, err = invoke("world", "show", str(TEMPLATE), str(path))
            self.assertEqual((code, err), (0, ""))
            self.assertIn("World: CLI world | Tick: 0", out)
            self.assertIn("Entities: 268", out)
            self.assertIn("controller:t4", out)
            self.assertIn("-> test_env/t3_0", out)
            self.assertIn("Top-level entities:", out)
            self.assertIn('"negentropy": false', out)
            code, out, err = invoke("world", "show", str(TEMPLATE), str(path), "--json")
            self.assertEqual((code, err), (0, ""))
            payload = json.loads(out)
            self.assertEqual(payload["template"]["id"], "frontier-v1")
            self.assertEqual(payload["data"], json.loads(path.read_text(encoding="utf-8")))
            leaf = next(e for e in payload["data"]["entities"] if e["name"] == "test_env/t3_0/t3v_0")
            code, out, err = invoke("world", "show", str(TEMPLATE), str(path), "--entity", leaf["id"], "--json")
            self.assertEqual((code, err), (0, ""))
            self.assertEqual(json.loads(out)["vars"], {"credit": 0})
            code, out, err = invoke("world", "show", str(TEMPLATE), str(path), "--entity", leaf["id"])
            self.assertEqual((code, err), (0, ""))
            self.assertIn("type: t3v (tier 3)", out)
            self.assertIn("controller_id: (none)", out)
            code, out, err = invoke("world", "show", str(TEMPLATE), str(path), "--entity", "ghost")
            self.assertEqual(code, 2)
            self.assertIn("unknown entity", err)
            self.assertEqual(path.read_bytes(), before)

    def test_call_persists_success_and_reports_rejection_without_writing(self):
        with workspace_tmpdir() as folder:
            path = self.initialize(folder)
            code, out, err = invoke(
                "world", "call", str(TEMPLATE), str(path), "set_negentropy",
                "--param", "value=true", "--trace",
            )
            self.assertEqual((code, err), (0, ""))
            self.assertIn("APPLIED set_negentropy | tick 0", out)
            self.assertIn('"event":"write"', out)
            self.assertIn('"negentropy": true', out)
            data = load_world_data(path)
            root = data.entities[data.root_id]
            self.assertTrue(root.vars["negentropy"])
            self.assertEqual(root.vars["credit"], 0)

            code, out, err = invoke(
                "world", "call", str(TEMPLATE), str(path), "add_credit",
                "--param", "x=100", "--json",
            )
            self.assertEqual((code, err), (0, ""))
            payload = json.loads(out)
            self.assertTrue(payload["applied"])
            self.assertIsNone(payload["error"])
            self.assertEqual(payload["root"]["vars"]["credit"], 100)
            self.assertEqual(payload["data"]["tick"], 0)
            self.assertEqual([event["event"] for event in payload["trace"]], ["write", "applied"])
            self.assertEqual(load_world_data(path).entities[data.root_id].vars["credit"], 100)

            before = path.read_bytes()
            code, out, err = invoke(
                "world", "call", str(TEMPLATE), str(path), "add_credit", "--param", "x=900",
            )
            self.assertEqual((code, err), (1, ""))
            self.assertIn("REJECTED add_credit", out)
            self.assertIn("No changes were committed", out)
            self.assertEqual(path.read_bytes(), before)

            code, out, err = invoke(
                "world", "call", str(TEMPLATE), str(path), "add_credit",
                "--param", "x=1", "--caller-tier", "1",
            )
            self.assertEqual(code, 2)
            self.assertIn("authorization denied", err)
            self.assertEqual(path.read_bytes(), before)

    def test_scoped_transfer_and_rejection_are_visible_through_cli(self):
        with workspace_tmpdir() as folder:
            path = self.initialize(folder)
            root_id = load_world_data(path).root_id
            code, out, err = invoke(
                "world", "call", str(TEMPLATE), str(path), "set_negentropy", "--param", "value=true"
            )
            self.assertEqual(code, 0)
            code, out, err = invoke(
                "world", "call", str(TEMPLATE), str(path), "set_credit", "--param", "x=100"
            )
            self.assertEqual(code, 0)
            code, out, err = invoke("world", "show", str(TEMPLATE), str(path), "--json")
            leaf = next(e for e in json.loads(out)["data"]["entities"] if e["name"] == "test_env/t3_0/t3v_0")
            args = (
                "world", "call", str(TEMPLATE), str(path), "transfer_credit",
                "--param", "x=30", "--scope", f"source={root_id}", "--scope", f"target={leaf['id']}",
                "--caller-tier", "1", "--json",
            )
            code, out, err = invoke(*args)
            self.assertEqual((code, err), (0, ""))
            payload = json.loads(out)
            self.assertTrue(payload["applied"])
            by_id = {entity["id"]: entity for entity in payload["data"]["entities"]}
            self.assertEqual(by_id[root_id]["vars"]["credit"], 70)
            self.assertEqual(by_id[leaf["id"]]["vars"]["credit"], 30)
            calls = [event for event in payload["trace"] if event["event"] == "call"]
            self.assertEqual([event["callee"] for event in calls], ["add_credit", "add_credit"])
            before = path.read_bytes()
            args = list(args)
            args[args.index("x=30")] = "x=1000"
            code, out, err = invoke(*args)
            self.assertEqual((code, err), (1, ""))
            self.assertFalse(json.loads(out)["applied"])
            self.assertEqual(json.loads(out)["trace"], [])
            self.assertEqual(path.read_bytes(), before)

    def test_advance_changes_only_tick_and_bad_cli_values_fail_cleanly(self):
        with workspace_tmpdir() as folder:
            path = self.initialize(folder)
            before = load_world_data(path)
            code, out, err = invoke("world", "advance", str(TEMPLATE), str(path), "3")
            self.assertEqual((code, err), (0, ""))
            self.assertIn("Tick: 0 -> 3", out)
            self.assertIn("does not invoke rules", out)
            after = load_world_data(path)
            self.assertEqual(after.tick, 3)
            for entity_id, entity in before.entities.items():
                self.assertEqual(after.entities[entity_id].vars, entity.vars)
            code, out, err = invoke("world", "advance", str(TEMPLATE), str(path), "0")
            self.assertEqual(code, 2)
            self.assertEqual(load_world_data(path).tick, 3)
            code, out, err = invoke(
                "world", "call", str(TEMPLATE), str(path), "add_credit", "--param", "x=not-json",
            )
            self.assertEqual(code, 2)
            self.assertIn("must be valid JSON", err)
            code, out, err = invoke(
                "world", "call", str(TEMPLATE), str(path), "spend_credit", "--param", "x=1.5",
            )
            self.assertEqual(code, 2)
            self.assertIn("must be int or bool", err)
            self.assertEqual(load_world_data(path).tick, 3)

    def test_incompatible_template_and_bad_template_return_readable_errors(self):
        with workspace_tmpdir() as folder:
            path = self.initialize(folder)
            before = path.read_bytes()
            raw = json.loads(TEMPLATE.read_text(encoding="utf-8"))
            raw["description"] += " edited"
            edited = folder / "edited.template.json"
            edited.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
            code, out, err = invoke("world", "show", str(edited), str(path))
            self.assertEqual(code, 2)
            self.assertIn("different revision", err)
            self.assertEqual(path.read_bytes(), before)
            broken = folder / "broken.template.json"
            broken.write_text('{"format": "wrong"}', encoding="utf-8")
            code, out, err = invoke("world", "validate", str(broken))
            self.assertEqual(code, 2)
            self.assertIn("error:", err)
            broken.write_text("{ not json", encoding="utf-8")
            code, out, err = invoke("world", "validate", str(broken))
            self.assertEqual(code, 2)
            self.assertIn("invalid JSON", err)


if __name__ == "__main__":
    unittest.main()
