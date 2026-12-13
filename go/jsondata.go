// The data as an ordered JSON tree: keys keep their order and numbers keep their kind (a whole number stays whole,
// even one too big for 64 bits), so whatever another edition wrote comes back exactly as it was.

package main

import (
	"math"
	"strconv"
	"strings"
	"unicode/utf8"
)

type Kind uint8

const (
	JNull Kind = iota
	JBool
	JInt
	JBig // a whole number beyond 64 bits, kept as its digits
	JFloat
	JStr
	JArr
	JObj
)

type J struct {
	K    Kind
	B    bool
	I    int64
	F    float64
	S    string // the text of JStr, or the digits of JBig
	A    []*J   // the items of JArr
	Keys []string
	Vals []*J // the values of JObj, in the order of Keys
}

func jNull() *J           { return &J{K: JNull} }
func jBool(b bool) *J     { return &J{K: JBool, B: b} }
func jInt(i int64) *J     { return &J{K: JInt, I: i} }
func jFloat(f float64) *J { return &J{K: JFloat, F: f} }
func jStr(s string) *J    { return &J{K: JStr, S: s} }
func jArr(items ...*J) *J { return &J{K: JArr, A: items} }
func jObj() *J            { return &J{K: JObj} }
func (j *J) isNull() bool { return j == nil || j.K == JNull }
func (j *J) isStr() bool  { return j != nil && j.K == JStr }
func (j *J) isObj() bool  { return j != nil && j.K == JObj }
func (j *J) isArr() bool  { return j != nil && j.K == JArr }
func (j *J) text() string { // the text of a string, or ""
	if j.isStr() {
		return j.S
	}
	return ""
}

// isNum: a number that is not true or false, and not infinite or NaN (Python's is_number).
func (j *J) isNum() bool {
	return j != nil && (j.K == JInt || j.K == JBig || (j.K == JFloat && !math.IsInf(j.F, 0) && !math.IsNaN(j.F)))
}

func (j *J) num() float64 {
	if j == nil {
		return 0
	}
	switch j.K {
	case JInt:
		return float64(j.I)
	case JFloat:
		return j.F
	case JBig:
		f, _ := strconv.ParseFloat(j.S, 64)
		return f
	}
	return 0
}

// truthy is Python's bool() of a value.
func (j *J) truthy() bool {
	if j == nil {
		return false
	}
	switch j.K {
	case JBool:
		return j.B
	case JInt:
		return j.I != 0
	case JBig:
		return true
	case JFloat:
		return j.F != 0
	case JStr:
		return j.S != ""
	case JArr:
		return len(j.A) > 0
	case JObj:
		return len(j.Keys) > 0
	}
	return false
}

func (j *J) get(key string) *J {
	if j.isObj() {
		for i, k := range j.Keys {
			if k == key {
				return j.Vals[i]
			}
		}
	}
	return nil
}

// set keeps the place of a key that is there and puts a new one at the end, as a Python dict does.
func (j *J) set(key string, v *J) {
	for i, k := range j.Keys {
		if k == key {
			j.Vals[i] = v
			return
		}
	}
	j.Keys = append(j.Keys, key)
	j.Vals = append(j.Vals, v)
}

func (j *J) del(key string) {
	for i, k := range j.Keys {
		if k == key {
			j.Keys = append(j.Keys[:i:i], j.Keys[i+1:]...)
			j.Vals = append(j.Vals[:i:i], j.Vals[i+1:]...)
			return
		}
	}
}

// copy is a deep copy.
func (j *J) copy() *J {
	if j == nil {
		return nil
	}
	c := *j
	if j.K == JArr {
		c.A = make([]*J, len(j.A))
		for i, v := range j.A {
			c.A[i] = v.copy()
		}
	} else if j.K == JObj {
		c.Keys = append([]string(nil), j.Keys...)
		c.Vals = make([]*J, len(j.Vals))
		for i, v := range j.Vals {
			c.Vals[i] = v.copy()
		}
	}
	return &c
}

// ---- reading ---------------------------------------------------------------------------------------------------

type jsonError struct{ msg string }

func (e *jsonError) Error() string { return e.msg }

type parser struct {
	s     string
	p     int
	depth int
	err   *jsonError
}

func (p *parser) fail(msg string) *J {
	if p.err == nil {
		line, col := 1, 1
		for i := 0; i < p.p && i < len(p.s); i++ {
			if p.s[i] == '\n' {
				line, col = line+1, 1
			} else {
				col++
			}
		}
		p.err = &jsonError{msg + " at line " + strconv.Itoa(line) + " column " + strconv.Itoa(col)}
	}
	return nil
}

func (p *parser) skip() {
	for p.p < len(p.s) && (p.s[p.p] == ' ' || p.s[p.p] == '\t' || p.s[p.p] == '\n' || p.s[p.p] == '\r') {
		p.p++
	}
}

func hexValue(s string) (rune, bool) {
	if len(s) < 4 {
		return 0, false
	}
	v, err := strconv.ParseUint(s[:4], 16, 32)
	if err != nil || strings.ContainsAny(s[:4], "+-_xX") {
		return 0, false
	}
	return rune(v), true
}

func (p *parser) str() (string, bool) {
	p.p++ // the opening quote
	var b strings.Builder
	for {
		if p.p >= len(p.s) {
			p.fail("unterminated string")
			return "", false
		}
		c := p.s[p.p]
		switch {
		case c == '"':
			p.p++
			return b.String(), true
		case c < 0x20:
			p.fail("control character in a string")
			return "", false
		case c != '\\':
			b.WriteByte(c)
			p.p++
			continue
		}
		p.p++ // the backslash
		if p.p >= len(p.s) {
			p.fail("unterminated string")
			return "", false
		}
		if i := strings.IndexByte(`"\/bfnrt`, p.s[p.p]); i >= 0 {
			b.WriteByte("\"\\/\b\f\n\r\t"[i])
			p.p++
			continue
		}
		if p.s[p.p] != 'u' {
			p.fail("bad escape in a string")
			return "", false
		}
		r, ok := hexValue(p.s[p.p+1:])
		if !ok {
			p.fail("bad \\u escape")
			return "", false
		}
		p.p += 5
		if r >= 0xd800 && r < 0xdc00 && strings.HasPrefix(p.s[p.p:], "\\u") {
			if low, ok := hexValue(p.s[p.p+2:]); ok && low >= 0xdc00 && low < 0xe000 {
				r = 0x10000 + (r-0xd800)<<10 + (low - 0xdc00)
				p.p += 6
			}
		}
		if (r >= 0xd800 && r < 0xe000) || r == 0 {
			r = 0xfffd // half of a pair (nothing a terminal could show), or a zero
		}
		b.WriteRune(r)
	}
}

func (p *parser) word(w string) bool {
	if strings.HasPrefix(p.s[p.p:], w) {
		p.p += len(w)
		return true
	}
	return false
}

func (p *parser) digits() int {
	start := p.p
	for p.p < len(p.s) && p.s[p.p] >= '0' && p.s[p.p] <= '9' {
		p.p++
	}
	return p.p - start
}

func (p *parser) value() *J {
	p.skip()
	if p.p >= len(p.s) {
		return p.fail("expecting a value")
	}
	c := p.s[p.p]
	switch {
	case c == '"':
		s, ok := p.str()
		if !ok {
			return nil
		}
		return jStr(s)
	case c == '{' || c == '[':
		if p.depth++; p.depth > 64 { // (in the words of the Python editions, which refuse the same files)
			if p.err == nil {
				p.err = &jsonError{"nested too deeply"}
			}
			return nil
		}
		obj := c == '{'
		j := &J{K: JArr}
		closing := byte(']')
		if obj {
			j.K, closing = JObj, '}'
		}
		p.p++
		p.skip()
		if p.p < len(p.s) && p.s[p.p] == closing {
			p.p++
			p.depth--
			return j
		}
		for {
			if obj {
				p.skip()
				if p.p >= len(p.s) || p.s[p.p] != '"' {
					return p.fail("expecting a quoted name")
				}
				key, ok := p.str()
				if !ok {
					return nil
				}
				p.skip()
				if p.p >= len(p.s) || p.s[p.p] != ':' {
					return p.fail("expecting ':'")
				}
				p.p++
				v := p.value()
				if v == nil {
					return nil
				}
				j.set(key, v) // a name given twice: the last value, in the place of the first (as Python does)
			} else {
				v := p.value()
				if v == nil {
					return nil
				}
				j.A = append(j.A, v)
			}
			p.skip()
			if p.p < len(p.s) && p.s[p.p] == ',' {
				p.p++
				continue
			}
			if p.p < len(p.s) && p.s[p.p] == closing {
				p.p++
				p.depth--
				return j
			}
			if obj {
				return p.fail("expecting ',' or '}'")
			}
			return p.fail("expecting ',' or ']'")
		}
	case p.word("true"):
		return jBool(true)
	case p.word("false"):
		return jBool(false)
	case p.word("null"):
		return jNull()
	case p.word("NaN"):
		return jFloat(math.NaN())
	case p.word("Infinity"):
		return jFloat(math.Inf(1))
	case p.word("-Infinity"):
		return jFloat(math.Inf(-1))
	case c == '-' || (c >= '0' && c <= '9'):
		// -?(0|[1-9][0-9]*)(.[0-9]+)?([eE][+-]?[0-9]+)?, like Python's json
		start := p.p
		if c == '-' {
			p.p++
		}
		if p.p >= len(p.s) || p.s[p.p] < '0' || p.s[p.p] > '9' {
			return p.fail("expecting a value")
		}
		if p.s[p.p] == '0' {
			p.p++
		} else {
			p.digits()
		}
		isFloat := false
		if p.p < len(p.s) && p.s[p.p] == '.' {
			p.p++
			if p.digits() == 0 {
				return p.fail("expecting digits after the point")
			}
			isFloat = true
		}
		if p.p < len(p.s) && (p.s[p.p] == 'e' || p.s[p.p] == 'E') {
			p.p++
			if p.p < len(p.s) && (p.s[p.p] == '+' || p.s[p.p] == '-') {
				p.p++
			}
			if p.digits() == 0 {
				return p.fail("expecting digits in the exponent")
			}
			isFloat = true
		}
		text := p.s[start:p.p]
		if isFloat {
			f, _ := strconv.ParseFloat(text, 64) // too big is infinite, as in Python
			return jFloat(f)
		}
		if i, err := strconv.ParseInt(text, 10, 64); err == nil {
			return jInt(i)
		}
		return &J{K: JBig, S: text}
	}
	return p.fail("expecting a value")
}

// parseJSON reads a whole text.
func parseJSON(text string) (*J, error) {
	if !utf8.ValidString(text) {
		return nil, &jsonError{"the text is not valid UTF-8"}
	}
	p := &parser{s: text}
	v := p.value()
	if v == nil {
		return nil, p.err
	}
	p.skip()
	if p.p < len(p.s) {
		p.fail("extra text after the data")
		return nil, p.err
	}
	return v, nil
}

// ---- writing ---------------------------------------------------------------------------------------------------

// floatRepr is Python's repr(float): the fewest digits that read back as the same number, written out in full from
// 0.0001 up to 10^16 (with ".0" when it is whole) and with an exponent outside that.
func floatRepr(x float64) string {
	switch {
	case math.IsNaN(x):
		return "NaN"
	case math.IsInf(x, 1):
		return "Infinity"
	case math.IsInf(x, -1):
		return "-Infinity"
	}
	e := strconv.FormatFloat(x, 'e', -1, 64) // like 1.5e-05 or 1e+16
	exp, _ := strconv.Atoi(e[strings.IndexByte(e, 'e')+1:])
	if exp < -4 || exp >= 16 {
		return e
	}
	f := strconv.FormatFloat(x, 'f', -1, 64)
	if !strings.ContainsRune(f, '.') {
		f += ".0"
	}
	return f
}

// jsonWriter writes like Python's json module: indent < 0 is json.dumps (", " and ": " between items), otherwise
// json.dump with that indent; ascii escapes everything outside ASCII, as ensure_ascii=True does.
type jsonWriter struct {
	b      strings.Builder
	indent int
	ascii  bool
}

func (w *jsonWriter) str(s string) {
	w.b.WriteByte('"')
	for _, r := range s {
		switch {
		case r == '"':
			w.b.WriteString(`\"`)
		case r == '\\':
			w.b.WriteString(`\\`)
		case r == '\n':
			w.b.WriteString(`\n`)
		case r == '\r':
			w.b.WriteString(`\r`)
		case r == '\t':
			w.b.WriteString(`\t`)
		case r == '\b':
			w.b.WriteString(`\b`)
		case r == '\f':
			w.b.WriteString(`\f`)
		case r < 0x20 || (w.ascii && r > 0x7e):
			if r > 0xffff {
				r -= 0x10000
				w.hex4(0xd800 + (r >> 10))
				w.hex4(0xdc00 + (r & 0x3ff))
			} else {
				w.hex4(r)
			}
		default:
			w.b.WriteRune(r)
		}
	}
	w.b.WriteByte('"')
}

func (w *jsonWriter) hex4(r rune) {
	const hexDigits = "0123456789abcdef"
	w.b.WriteString(`\u`)
	for shift := 12; shift >= 0; shift -= 4 {
		w.b.WriteByte(hexDigits[(r>>uint(shift))&15])
	}
}

func (w *jsonWriter) newline(level int) {
	if w.indent >= 0 {
		w.b.WriteByte('\n')
		w.b.WriteString(strings.Repeat(" ", w.indent*level))
	}
}

func (w *jsonWriter) value(j *J, level int) {
	switch j.K {
	case JNull:
		w.b.WriteString("null")
	case JBool:
		if j.B {
			w.b.WriteString("true")
		} else {
			w.b.WriteString("false")
		}
	case JInt:
		w.b.WriteString(strconv.FormatInt(j.I, 10))
	case JBig:
		w.b.WriteString(j.S)
	case JFloat:
		w.b.WriteString(floatRepr(j.F))
	case JStr:
		w.str(j.S)
	default:
		obj := j.K == JObj
		n := len(j.A)
		open, closing := "[", "]"
		if obj {
			n, open, closing = len(j.Keys), "{", "}"
		}
		if n == 0 {
			w.b.WriteString(open + closing)
			return
		}
		w.b.WriteString(open)
		for i := 0; i < n; i++ {
			if i > 0 {
				w.b.WriteByte(',')
				if w.indent < 0 {
					w.b.WriteByte(' ')
				}
			}
			w.newline(level + 1)
			if obj {
				w.str(j.Keys[i])
				w.b.WriteString(": ")
				w.value(j.Vals[i], level+1)
			} else {
				w.value(j.A[i], level+1)
			}
		}
		w.newline(level)
		w.b.WriteString(closing)
	}
}

// dumpFile is json.dump(data, ensure_ascii=False, indent=1): how every edition writes the data file.
func dumpFile(j *J) string {
	w := &jsonWriter{indent: 1}
	w.value(j, 0)
	return w.b.String()
}

// dumpCompact is json.dumps(value): how the web editions answer the page.
func dumpCompact(j *J) string {
	w := &jsonWriter{indent: -1, ascii: true}
	w.value(j, 0)
	return w.b.String()
}
