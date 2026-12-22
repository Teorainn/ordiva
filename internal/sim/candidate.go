package sim

import (
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"maps"
	"slices"
	"strings"
	"unicode"
	"unicode/utf8"
)

// These capabilities are projected only to the current owner. The client uses
// them to describe the DSL. The world recomputes them before every registration.
type CardPermissions struct {
	Families, Fields []string
	MaxAmount        int
}

func (w *World) cardPermissions(e *Entity) *CardPermissions {
	if !e.Active() || !e.Core() && !e.T2() {
		return nil
	}
	p := &CardPermissions{Fields: []string{"balance", "hp"}, MaxAmount: w.Defs[Money].High()}
	if !w.ClockHidden {
		p.Fields = append(p.Fields, "tick")
	}
	switch {
	case e.Core():
		p.Families = []string{"factory", "lock", "allow", "intercept"}
	case e.Kind == "tower":
		p.Families = []string{"sight", "strike", "scan", "shield"}
	case !e.Fixed:
		p.Families = []string{"return", "gather", "route", "sight", "scan", "strike", "shield", "break", "drop"}
		p.Fields = append(p.Fields, "cargo", "available")
	default:
		return nil
	}
	return p
}

var invalidCandidate = errors.New("只接受符合卡片规范的单个 JSON 对象，请检查字段、大小写和重复键")

// Go's ordinary struct unmarshalling accepts case aliases, duplicate keys and
// null for scalars. The wire format of model output intentionally accepts none.
func exactObject(raw []byte, keys ...string) (map[string]json.RawMessage, error) {
	d := json.NewDecoder(bytes.NewReader(raw))
	if tok, err := d.Token(); err != nil || tok != json.Delim('{') {
		return nil, invalidCandidate
	}
	m := make(map[string]json.RawMessage, len(keys))
	for d.More() {
		tok, err := d.Token()
		k, ok := tok.(string)
		if err != nil || !ok || !slices.Contains(keys, k) || m[k] != nil {
			return nil, invalidCandidate
		}
		var value json.RawMessage
		if d.Decode(&value) != nil || bytes.Equal(value, []byte("null")) {
			return nil, invalidCandidate
		}
		m[k] = value
	}
	if tok, err := d.Token(); err != nil || tok != json.Delim('}') || d.Decode(new(any)) != io.EOF {
		return nil, invalidCandidate
	}
	return m, nil
}

func parseCondition(raw []byte, permissions *CardPermissions, depth int, remaining *int) (Expr, error) {
	*remaining--
	if depth > 6 || *remaining < 0 {
		return Expr{}, errors.New("表达式深度或执行预算超限")
	}
	m, err := exactObject(raw, "Op", "Args", "Field", "N")
	var e Expr
	if err != nil || json.Unmarshal(m["Op"], &e.Op) != nil {
		return Expr{}, invalidCandidate
	}
	switch e.Op {
	case "always":
		if len(m) != 1 {
			return Expr{}, invalidCandidate
		}
	case "and", "or":
		var args []json.RawMessage
		if len(m) != 2 || json.Unmarshal(m["Args"], &args) != nil || len(args) < 2 || len(args) > 8 {
			return Expr{}, invalidCandidate
		}
		for _, a := range args {
			child, err := parseCondition(a, permissions, depth+1, remaining)
			if err != nil {
				return Expr{}, err
			}
			e.Args = append(e.Args, child)
		}
	case "eq", "ge", "gt", "le", "lt":
		if len(m) != 3 || json.Unmarshal(m["Field"], &e.Field) != nil || json.Unmarshal(m["N"], &e.N) != nil {
			return Expr{}, invalidCandidate
		}
		if !slices.Contains(permissions.Fields, e.Field) {
			return Expr{}, errors.New("所选实体无权读取此字段")
		}
	default:
		return Expr{}, errors.New("条件操作符不在许可列表")
	}
	return e, nil
}

func validLabel(s string) bool {
	return strings.TrimSpace(s) != "" && strings.IndexFunc(s, func(r rune) bool { return !unicode.IsPrint(r) || r == utf8.RuneError }) == -1
}

func parseCandidate(raw string, permissions *CardPermissions) (Card, error) {
	if len(raw) > 8192 || !utf8.ValidString(raw) {
		return Card{}, errors.New("卡片超出 8192 字节或编码无效")
	}
	m, err := exactObject([]byte(raw), "Family", "Name", "Desc", "Amount", "When")
	var family string
	if err != nil || len(m) != 5 || json.Unmarshal(m["Family"], &family) != nil {
		return Card{}, invalidCandidate
	}
	if permissions == nil || !slices.Contains(permissions.Families, family) {
		return Card{}, errors.New("卡片类型与所选实体权限不符")
	}
	// No provider may supply executable actions, references, identities, scope
	// or version. All of these originate in the server-side preset registry.
	c := Presets()[family]
	if json.Unmarshal(m["Name"], &c.Name) != nil || json.Unmarshal(m["Desc"], &c.Desc) != nil || json.Unmarshal(m["Amount"], &c.Amount) != nil || !validLabel(c.Name) || !validLabel(c.Desc) {
		return Card{}, invalidCandidate
	}
	if c.Amount < 0 || c.Amount > permissions.MaxAmount || c.Amount != 0 && family != "return" && family != "gather" && family != "factory" {
		return Card{}, errors.New("数量不符合此类型的取值范围")
	}
	budget := 40
	c.When, err = parseCondition(m["When"], permissions, 1, &budget)
	return c, err
}

// Both player-generated and externally imported DSL enter here. Only a
// successful, requested in-game generation debits Token. This never loads it.
func (w *World) registerCandidate(i Intent) Result {
	c := i.Cmd
	e := w.Units[c.Actor]
	if !e.Owns(i.Player) || !e.Active() || c.Draft != nil || c.Goal != "" || c.Source != "" || c.Fault != "" {
		return No("请选择可用的本方实体并仅提交卡片数据")
	}
	draft, err := parseCandidate(c.Payload, w.cardPermissions(e))
	if err != nil {
		return w.Reject(i, err.Error())
	}
	generated := c.Op == "generate" && c.Mode == "player"
	if generated {
		draft.Source = "玩家 API"
	} else if c.Op == "import" && c.Mode == "" {
		draft.Source = "外部导入"
	} else {
		return No("不支持的卡片来源")
	}
	// Preview replacement against the actual bindings without mutating the
	// registry. A zero Chip balance does not prevent registration.
	preview := *w
	preview.Cards = maps.Clone(w.Cards)
	draft.ID = "candidate"
	draft.Owner = i.Player
	preview.Cards[draft.ID] = draft
	combined := replaceCards(&preview, e.Cards, []string{draft.ID})
	if _, err := preview.loadCost(i.Player, e.Level, e.Kind, combined); err != nil {
		return w.Reject(i, err.Error())
	}
	res := w.publish(i, draft, generated)
	if res.OK && !generated {
		w.Players[i.Player].Imported++
	}
	return res
}
