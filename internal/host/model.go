package host

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strings"
	"time"

	"ordiva/internal/sim"
)

// LivePolicy is fixed for this release per the owner's instruction. The
// interface stays testable without credentials or an external model.
const LivePolicy = false

type Model struct {
	Name          string
	endpoint, key string
}
type modelRequest struct {
	Endpoint, Name, Key, Action, Goal, Actor, World, ID string
	Consent                                             bool
}

func validateModel(r modelRequest) (*Model, error) {
	u, err := url.Parse(r.Endpoint)
	if err != nil || u.Scheme != "https" || u.Hostname() == "" || u.User != nil || u.RawQuery != "" || u.Fragment != "" || len(r.Name) < 1 || len(r.Key) < 1 {
		return nil, errors.New("请使用不含查询参数的 HTTPS 地址、模型名和 Host 密钥")
	}
	return &Model{Name: r.Name, endpoint: r.Endpoint, key: r.Key}, nil
}

// Infer accepts a standalone player goal only. World state, ledgers, names,
// inventories and authorization headers never enter the prompt or evidence.
func (m *Model) Infer(goal, fault string) ([]byte, error) {
	if !LivePolicy || m == nil {
		return nil, errors.New("当前版本未授权真实调用")
	}
	schema := `Return a single JSON object with fields "Amount" (positive integer cargo threshold) and "Early" (boolean, return with cargo if the source is empty). Parse only this delivery policy. Use Amount 0 if unsupported. Do not emit any other content.`
	body, _ := json.Marshal(map[string]any{"model": m.Name, "messages": []map[string]string{{"role": "system", "content": schema}, {"role": "user", "content": goal}}, "max_tokens": 120, "stream": false})
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
	defer cancel()
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, m.endpoint, bytes.NewReader(body))
	if err != nil {
		return nil, errors.New("模型请求地址不可用")
	}
	req.Header.Set("Authorization", "Bearer "+m.key)
	req.Header.Set("Content-Type", "application/json")
	client := http.Client{CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	resp, err := client.Do(req)
	if err != nil {
		return nil, errors.New("真实连接不可用，未切换模拟")
	}
	defer resp.Body.Close()
	if resp.StatusCode != 200 {
		return nil, fmt.Errorf("服务返回 HTTP %d，未切换模拟", resp.StatusCode)
	}
	var result struct {
		Choices []struct {
			Message struct {
				Content string `json:"content"`
			} `json:"message"`
		} `json:"choices"`
	}
	if json.NewDecoder(io.LimitReader(resp.Body, 32768)).Decode(&result) != nil || len(result.Choices) != 1 {
		return nil, errors.New("服务回执无效")
	}
	return parseDelivery(result.Choices[0].Message.Content)
}
func parseDelivery(content string) ([]byte, error) {
	var obj struct {
		Amount int
		Early  *bool
	}
	d := json.NewDecoder(strings.NewReader(content))
	d.DisallowUnknownFields()
	if d.Decode(&obj) != nil || d.Decode(new(any)) != io.EOF || obj.Early == nil || obj.Amount <= 0 || obj.Amount > 1000000 {
		return nil, errors.New("无法校验回运条件")
	}
	c := sim.Presets()["return"]
	c.Name = fmt.Sprintf("带回 %d", obj.Amount)
	c.Desc = fmt.Sprintf("携带 %d 时回运", obj.Amount)
	if *obj.Early {
		c.Desc += "，产点为空且有货时提前回运"
	}
	c.Amount = obj.Amount
	c.When = sim.Threshold(obj.Amount, *obj.Early)
	return json.Marshal(c)
}
func (s *Server) modelAction(w http.ResponseWriter, r *http.Request) {
	s.mu.Lock()
	defer s.mu.Unlock()
	u := s.sessions[auth(r)]
	if u == nil || !u.Host || !u.Debug {
		send(w, 403, sim.No("需要 Host 授权"))
		return
	}
	if !LivePolicy {
		send(w, 403, sim.No("按本轮约定仅使用模拟数据，真实模型未配置、未发出请求"))
		return
	}
	var info modelRequest
	if !read(w, r, &info) {
		return
	}
	if !info.Consent {
		send(w, 403, sim.No("尚未授权"))
		return
	}
	switch info.Action {
	case "clear":
		s.provider = nil
		send(w, 200, sim.Yes("已清除"))
	case "configure":
		m, err := validateModel(info)
		if err != nil {
			send(w, 400, sim.No(err.Error()))
			return
		}
		s.provider = m
		send(w, 200, sim.Yes("仅在主机内存生效"))
	case "generate":
		if s.provider == nil || info.World != u.World || !safeID.MatchString(info.ID) {
			send(w, 400, sim.No("请确认身份、请求号与模型"))
			return
		}
		a := s.worlds[u.World]
		n := copyState(a)
		cmd := sim.Command{Op: "generate", Actor: info.Actor, Mode: "real", Goal: info.Goal, Request: u.Player + "_" + info.ID}
		result := n.World.Generate(u.Player, cmd, "live/"+s.provider.Name, s.provider.Infer)
		if err := s.store.save(n, nil, false, a.World.Seq, false); err != nil {
			result = s.failed(err)
		} else {
			s.worlds[u.World] = n
			s.signal(u.World)
		}
		send(w, 200, result)
	default:
		send(w, 400, sim.No("未知操作"))
	}
}
