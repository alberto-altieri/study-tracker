// The console look's drawing: colours for every kind of terminal, a grid of cells that is drawn into, the screen
// that sends only what changed, and the keys as names.

package main

import (
	"math"
	"os"
	"strconv"
	"strings"
	"unicode/utf8"
)

const (
	Bold  = 1
	Dim   = 2
	Under = 4
	Rev   = 8
	NC    = -1 // no colour: keep whatever is there
)

// ---- colours -----------------------------------------------------------------------------------------------------

func rgb(c int32) (int, int, int) { return int(c>>16) & 255, int(c>>8) & 255, int(c) & 255 }

// mix is the colour a moved a fraction t of the way to b.
func mix(a, b int32, t float64) int32 {
	r1, g1, b1 := rgb(a)
	r2, g2, b2 := rgb(b)
	ch := func(x, y int) int32 { return int32(float64(x) + float64(y-x)*t + 0.5) }
	return ch(r1, r2)<<16 | ch(g1, g2)<<8 | ch(b1, b2)
}

func luminance(c int32) float64 {
	lin := func(v int) float64 {
		x := float64(v) / 255
		if x <= 0.03928 {
			return x / 12.92
		}
		return math.Pow((x+0.055)/1.055, 2.4)
	}
	r, g, b := rgb(c)
	return 0.2126*lin(r) + 0.7152*lin(g) + 0.0722*lin(b)
}

var ansi16 = [16][3]int{{0, 0, 0}, {205, 0, 0}, {0, 205, 0}, {205, 205, 0}, {0, 0, 238}, {205, 0, 205}, {0, 205, 205},
	{229, 229, 229}, {127, 127, 127}, {255, 0, 0}, {0, 255, 0}, {255, 255, 0}, {92, 92, 255}, {255, 0, 255},
	{0, 255, 255}, {255, 255, 255}}
var cube = [6]int{0, 95, 135, 175, 215, 255}

func distance(r1, g1, b1, r2, g2, b2 int) int {
	return 2*(r1-r2)*(r1-r2) + 4*(g1-g2)*(g1-g2) + 3*(b1-b2)*(b1-b2)
}

func nearest16(c int32, count int) int {
	r, g, b := rgb(c)
	best := 0
	for i := 1; i < count; i++ {
		if distance(ansi16[i][0], ansi16[i][1], ansi16[i][2], r, g, b) < distance(ansi16[best][0], ansi16[best][1], ansi16[best][2], r, g, b) {
			best = i
		}
	}
	return best
}

// cubeStep is the step of the 256-colour cube nearest to v (the first one on a tie).
func cubeStep(v int) int {
	switch {
	case v < 48:
		return 0
	case v <= 115:
		return 1
	}
	return (v - 36) / 40
}

func nearest256(c int32) int {
	r, g, b := rgb(c)
	cr, cg, cb := cubeStep(r), cubeStep(g), cubeStep(b)
	grey := int(math.Ceil((float64(r+g+b)/3.0-8)/10 - 0.5))
	grey = max(0, min(23, grey))
	level := 8 + 10*grey
	if distance(level, level, level, r, g, b) < distance(cube[cr], cube[cg], cube[cb], r, g, b) {
		return 232 + grey
	}
	return 16 + 36*cr + 6*cg + cb
}

// Colours turns colours and attributes into escape sequences for the colour depth of the terminal: 24 (true
// colour), 256, 16, or 0 (no colour at all: only bold, underline and reverse video).
type Colours struct {
	depth int
	cache map[[3]int32]string
}

func newColours(depth int) *Colours { return &Colours{depth: depth, cache: map[[3]int32]string{}} }

func (c *Colours) sgr(fg, bg int32, attrs uint8) string {
	key := [3]int32{fg, bg, int32(attrs)}
	if out, ok := c.cache[key]; ok {
		return out
	}
	codes := []string{"0"}
	if attrs&Bold != 0 {
		codes = append(codes, "1")
	}
	if attrs&Dim != 0 && c.depth == 0 {
		codes = append(codes, "2")
	}
	if attrs&Under != 0 {
		codes = append(codes, "4")
	}
	if attrs&Rev != 0 {
		codes = append(codes, "7")
	}
	if c.depth != 0 {
		codes = append(codes, c.pair(fg, bg)...)
	}
	out := "\x1b[" + strings.Join(codes, ";") + "m"
	c.cache[key] = out
	return out
}

func (c *Colours) pair(fg, bg int32) []string {
	var out []string
	switch c.depth {
	case 24:
		if fg != NC {
			r, g, b := rgb(fg)
			out = append(out, "38;2;"+strconv.Itoa(r)+";"+strconv.Itoa(g)+";"+strconv.Itoa(b))
		}
		if bg != NC {
			r, g, b := rgb(bg)
			out = append(out, "48;2;"+strconv.Itoa(r)+";"+strconv.Itoa(g)+";"+strconv.Itoa(b))
		}
	case 256:
		f, b := -1, -1
		if fg != NC {
			f = nearest256(fg)
		}
		if bg != NC {
			b = nearest256(bg)
		}
		if f >= 0 && f == b { // never let the text vanish into its background
			f = 16
			if luminance(bg) < 0.4 {
				f = 231
			}
		}
		if f >= 0 {
			out = append(out, "38;5;"+strconv.Itoa(f))
		}
		if b >= 0 {
			out = append(out, "48;5;"+strconv.Itoa(b))
		}
	default:
		f, b := -1, -1
		if fg != NC {
			f = nearest16(fg, 16)
		}
		if bg != NC {
			b = nearest16(bg, 8)
		}
		if f >= 0 && b >= 0 && f == b {
			f = 0
			if luminance(bg) < 0.4 {
				f = 15
			}
		}
		if f >= 0 {
			if f < 8 {
				out = append(out, strconv.Itoa(30+f))
			} else {
				out = append(out, strconv.Itoa(82+f))
			}
		}
		if b >= 0 {
			out = append(out, strconv.Itoa(40+b))
		}
	}
	return out
}

// detectDepth is how many colours the terminal can show. choice: auto, 24, 256, 16 or 0.
func detectDepth(choice string) int {
	if choice != "auto" {
		n, _ := strconv.Atoi(choice)
		return n
	}
	env := os.Getenv
	if env("NO_COLOR") != "" {
		return 0
	}
	if ct := strings.ToLower(env("COLORTERM")); ct == "truecolor" || ct == "24bit" || env("WT_SESSION") != "" {
		return 24
	}
	switch env("TERM_PROGRAM") {
	case "iTerm.app", "vscode", "WezTerm", "Hyper", "ghostty":
		return 24
	}
	if env("KONSOLE_VERSION") != "" {
		return 24
	}
	term := env("TERM")
	switch {
	case term == "dumb":
		return 0
	case strings.Contains(term, "direct") || strings.Contains(term, "truecolor"):
		return 24
	case strings.Contains(term, "256"):
		return 256
	case windows:
		return 24 // Windows 10 and newer
	case term != "":
		return 16
	}
	return 0
}

// ---- text --------------------------------------------------------------------------------------------------------

func inRanges(r rune, ranges []runeRange) bool {
	lo, hi := 0, len(ranges)-1
	for lo <= hi {
		mid := (lo + hi) / 2
		switch {
		case r < ranges[mid].lo:
			hi = mid - 1
		case r > ranges[mid].hi:
			lo = mid + 1
		default:
			return true
		}
	}
	return false
}

func charWidth(r rune) int {
	if r < 0x300 {
		if r >= 32 && r != 127 {
			return 1
		}
		return 0
	}
	if inRanges(r, zeroRanges) {
		return 0
	}
	if inRanges(r, wideRanges) {
		return 2
	}
	return 1
}

// clean is text from the data file with anything that could upset the terminal taken out.
func clean(text string) string {
	var b strings.Builder
	for _, r := range text {
		if r >= ' ' && r != 0x7f && !(r >= 0x80 && r < 0xa0) {
			b.WriteRune(r)
		}
	}
	return b.String()
}

func textWidth(text string) int {
	n := 0
	for _, r := range text {
		n += charWidth(r)
	}
	return n
}

// clip is text cut to fit width columns, with ... when something was cut off.
func clip(text string, width int) string {
	if width <= 0 {
		return ""
	}
	if textWidth(text) <= width {
		return text
	}
	keep := 0
	if width > 3 {
		keep = width - 3
	}
	var b strings.Builder
	used := 0
	for _, r := range text {
		w := charWidth(r)
		if used+w > keep {
			break
		}
		b.WriteRune(r)
		used += w
	}
	if width > 3 {
		b.WriteString("...")
	}
	return b.String()
}

// wrap is text broken into lines of at most width columns (at least one line).
func wrap(text string, width int) []string {
	var lines []string
	line := ""
	for _, word := range strings.Split(clean(text), " ") {
		if line != "" && textWidth(line)+1+textWidth(word) > width {
			lines = append(lines, line)
			line = ""
		}
		if line == "" {
			line = word
		} else {
			line += " " + word
		}
	}
	lines = append(lines, line)
	if width <= 0 {
		return []string{""}
	}
	for i := range lines {
		lines[i] = clip(lines[i], width)
	}
	return lines
}

// ---- the grid ----------------------------------------------------------------------------------------------------

// Cell: Ch is "" for the second half of a double-width character; it may carry combining marks after its character.
type Cell struct {
	Ch     string
	Fg, Bg int32
	At     uint8
}

type Canvas struct {
	W, H int
	Grow bool
	base Cell
	Rows [][]Cell
}

func newCanvas(w, h int, fg, bg int32, grow bool) *Canvas {
	cv := &Canvas{W: w, Grow: grow, base: Cell{" ", fg, bg, 0}}
	for i := 0; i < h; i++ {
		cv.addRow()
	}
	return cv
}

func (cv *Canvas) addRow() {
	row := make([]Cell, cv.W)
	for i := range row {
		row[i] = cv.base
	}
	cv.Rows = append(cv.Rows, row)
	cv.H++
}

func (cv *Canvas) unpair(row []Cell, x int) {
	if row[x].Ch == "" {
		if x > 0 {
			row[x-1].Ch = " "
		}
	} else if x+1 < cv.W && row[x+1].Ch == "" {
		row[x+1].Ch = " "
	}
}

func pick(c, old int32) int32 {
	if c != NC {
		return c
	}
	return old
}

// PutBA draws text from column x of row y and returns how many columns it took. NC keeps the colour there.
func (cv *Canvas) PutBA(x, y int, text string, fg, bg int32, attrs uint8) int {
	if y < 0 || x >= cv.W {
		return textWidth(text)
	}
	if y >= cv.H && cv.Grow {
		for cv.H <= min(y, 4000) {
			cv.addRow()
		}
	}
	if y >= cv.H {
		return textWidth(text)
	}
	row, start := cv.Rows[y], x
	for _, r := range text {
		cw := charWidth(r)
		if cw == 0 {
			if x > 0 && x <= cv.W && row[x-1].Ch != "" {
				row[x-1].Ch += string(r)
			}
			continue
		}
		if x >= cv.W {
			x += cw
			continue
		}
		if x < 0 || (cw == 2 && x+1 >= cv.W) {
			if cw == 2 && x+1 == cv.W && x >= 0 { // no room for the second half
				cv.unpair(row, x)
				old := row[x]
				row[x] = Cell{" ", pick(fg, old.Fg), pick(bg, old.Bg), attrs}
			}
			x += cw
			continue
		}
		old := row[x]
		cell := Cell{string(r), pick(fg, old.Fg), pick(bg, old.Bg), attrs}
		cv.unpair(row, x)
		if cw == 2 {
			cv.unpair(row, x+1)
		}
		row[x] = cell
		if cw == 2 {
			cell.Ch = ""
			row[x+1] = cell
		}
		x += cw
	}
	return x - start
}

func (cv *Canvas) Put(x, y int, text string, fg int32) int { return cv.PutBA(x, y, text, fg, NC, 0) }
func (cv *Canvas) PutA(x, y int, text string, fg int32, attrs uint8) int {
	return cv.PutBA(x, y, text, fg, NC, attrs)
}

func (cv *Canvas) Fill(x, y, w, h int, bg int32) {
	for yy := max(0, y); yy < y+h; yy++ {
		if x >= 0 {
			cv.PutBA(x, yy, strings.Repeat(" ", max(0, w)), NC, bg, 0)
		} else {
			cv.PutBA(0, yy, strings.Repeat(" ", max(0, w+x)), NC, bg, 0)
		}
	}
}

// Recolour changes the colours (and with attrs >= 0, the attributes) of a block of cells, keeping the characters.
func (cv *Canvas) Recolour(x, y, w, h int, fg, bg int32, attrs int) {
	for yy := max(0, y); yy < min(cv.H, y+h); yy++ {
		row := cv.Rows[yy]
		for xx := max(0, x); xx < min(cv.W, x+w); xx++ {
			c := &row[xx]
			c.Fg, c.Bg = pick(fg, c.Fg), pick(bg, c.Bg)
			if attrs >= 0 {
				c.At = uint8(attrs)
			}
		}
	}
}

func (cv *Canvas) VLine(x, y, h int, ch string, fg int32) {
	for yy := y; yy < y+h; yy++ {
		cv.Put(x, yy, ch, fg)
	}
}

// Box is a frame; the title sits in its top edge.
func (cv *Canvas) Box(x, y, w, h int, fg, bg int32, double bool, title string, titleFg int32, attrs uint8) {
	if w < 2 || h < 2 {
		return
	}
	l := []string{"┌", "┐", "└", "┘", "─", "│"}
	if double {
		l = []string{"╔", "╗", "╚", "╝", "═", "║"}
	}
	cv.PutBA(x, y, l[0]+strings.Repeat(l[4], w-2)+l[1], fg, bg, attrs)
	cv.PutBA(x, y+h-1, l[2]+strings.Repeat(l[4], w-2)+l[3], fg, bg, attrs)
	for yy := y + 1; yy < y+h-1; yy++ {
		cv.PutBA(x, yy, l[5], fg, bg, attrs)
		cv.PutBA(x+w-1, yy, l[5], fg, bg, attrs)
	}
	if title != "" && w > 6 {
		cv.PutBA(x+2, y, " "+clip(title, w-6)+" ", pick(titleFg, fg), bg, attrs|Bold)
	}
}

// Blit copies a block of another canvas onto this one.
func (cv *Canvas) Blit(src *Canvas, x, y, sx, sy, w, h int) {
	for j := 0; j < h; j++ {
		yy := y + j
		if yy < 0 || yy >= cv.H || sy+j >= src.H {
			continue
		}
		row := src.Rows[sy+j]
		for i := 0; i < w; i++ {
			xx := x + i
			if xx >= 0 && xx < cv.W && sx+i < src.W {
				cell := row[sx+i]
				if cell.Ch == "" && i == 0 {
					cell.Ch = " "
				}
				cv.unpair(cv.Rows[yy], xx)
				cv.Rows[yy][xx] = cell
			}
		}
	}
}

// DimAll makes everything fainter, as behind a dialog: colours move towards their background and the dim attribute is
// set (a terminal without colours shows that one instead).
func (cv *Canvas) DimAll(amount float64) {
	for _, row := range cv.Rows {
		for i := range row {
			c := &row[i]
			if c.Fg != NC && c.Bg != NC {
				c.Fg = mix(c.Fg, c.Bg, amount)
			}
			c.At |= Dim
		}
	}
}

// ---- the screen --------------------------------------------------------------------------------------------------

var asciiFallback = map[rune]string{
	'─': "-", '│': "|", '┌': "+", '┐': "+", '└': "+", '┘': "+", '├': "+", '┤': "+", '┬': "+", '┴': "+", '┼': "+",
	'═': "=", '║': "|", '╔': "+", '╗': "+", '╚': "+", '╝': "+", '╠': "+", '╣': "+", '╦': "+", '╩': "+", '╬': "+",
	'╤': "+", '╧': "+", '█': "#", '▀': "'", '▄': "_", '▌': "[", '▐': "]", '░': ".", '▒': ":", '▓': "%", '●': "*",
	'○': "o", '■': "#", '□': "o", '►': ">", '◄': "<", '▲': "^", '▼': "v", '↑': "^", '↓': "v", '←': "<", '→': ">",
	'·': ".", '•': "*", '×': "x", '…': "~"}

// plain is one cell in ASCII, as many columns wide as before (so that nothing after it moves).
func plain(ch string) string {
	r, _ := utf8.DecodeRuneInString(ch)
	if s, ok := asciiFallback[r]; ok {
		return s
	}
	if r < 0x80 {
		return string(r)
	}
	return strings.Repeat("?", charWidth(r))
}

// Screen is what the terminal shows. Drawing a new canvas sends only what differs.
type Screen struct {
	colours *Colours
	ascii   bool
	shown   [][]Cell
}

func (s *Screen) forget() { s.shown = nil }

func (s *Screen) run(b *strings.Builder, row []Cell, a, z int) {
	var last [3]int32
	have := false
	for x := a; x <= z; x++ {
		c := row[x]
		if c.Ch == "" {
			continue
		}
		ch := c.Ch
		if s.ascii {
			ch = plain(ch)
		}
		if style := [3]int32{c.Fg, c.Bg, int32(c.At)}; !have || style != last {
			last, have = style, true
			b.WriteString(s.colours.sgr(c.Fg, c.Bg, c.At))
		}
		b.WriteString(ch)
	}
}

func sameRow(a, b []Cell) bool {
	for i := range a {
		if a[i] != b[i] {
			return false
		}
	}
	return true
}

// draw returns the escape sequences that turn what the terminal shows into canvas ("" when nothing changed).
func (s *Screen) draw(cv *Canvas) string {
	full := s.shown == nil || len(s.shown) != cv.H || (cv.H > 0 && len(s.shown[0]) != cv.W)
	var b strings.Builder
	if full {
		b.WriteString("\x1b[0m\x1b[2J")
	}
	for y, row := range cv.Rows {
		var old []Cell
		if !full {
			old = s.shown[y]
			if sameRow(old, row) {
				continue
			}
		}
		a, z := 0, cv.W-1
		if old != nil {
			for a <= z && old[a] == row[a] {
				a++
			}
			for z >= a && old[z] == row[z] {
				z--
			}
			if a > 0 && row[a].Ch == "" {
				a--
			}
			if z+1 < cv.W && row[z+1].Ch == "" {
				z++
			}
		}
		b.WriteString("\x1b[" + strconv.Itoa(y+1) + ";" + strconv.Itoa(a+1) + "H")
		s.run(&b, row, a, z)
	}
	s.shown = make([][]Cell, len(cv.Rows))
	for i, row := range cv.Rows {
		s.shown[i] = append([]Cell(nil), row...)
	}
	if b.Len() == 0 {
		return ""
	}
	return b.String() + "\x1b[0m"
}

// ---- keys --------------------------------------------------------------------------------------------------------

var ctrlKeys = map[byte]string{'\r': "enter", '\n': "enter", '\t': "tab", 0x7f: "bs", 0x08: "bs", 0x03: "ctrl-c",
	0x13: "ctrl-s", 0x15: "ctrl-u", 0x01: "ctrl-a", 0x05: "ctrl-e", 0x0c: "ctrl-l", 0x1b: "esc", 0x04: "ctrl-d",
	0x0b: "ctrl-k", 0x17: "ctrl-w"}
var csiNames = map[byte]string{'A': "up", 'B': "down", 'C': "right", 'D': "left", 'H': "home", 'F': "end", 'Z': "btab",
	'P': "f1", 'Q': "f2", 'R': "f3", 'S': "f4"}
var tildeNames = map[string]string{"1": "home", "7": "home", "4": "end", "8": "end", "2": "ins", "3": "del", "5": "pgup",
	"6": "pgdn", "11": "f1", "12": "f2", "13": "f3", "14": "f4", "15": "f5"}

func ctrlKey(c rune) string {
	if c < 0x80 {
		if name, ok := ctrlKeys[byte(c)]; ok {
			return name
		}
	}
	return string(c)
}

// parseKeys turns raw terminal bytes into key names. It returns the keys and the bytes that are not a whole key yet.
// A lone Escape is only reported with flush (nothing else arrived right after it).
func parseKeys(buf []byte, flush bool) ([]string, []byte) {
	var keys []string
	i, n := 0, len(buf)
	for i < n {
		b := buf[i]
		if b == 0x1b {
			if i+1 >= n {
				if !flush {
					break
				}
				keys = append(keys, "esc")
				i++
				continue
			}
			if buf[i+1] == '[' || buf[i+1] == 'O' { // ESC [ ... or ESC O ...
				j := i + 2
				for j < n && !(buf[j] >= 0x40 && buf[j] <= 0x7e) {
					j++
				}
				if j >= n {
					if !flush {
						break
					}
					keys = append(keys, "esc")
					i++
					continue
				}
				final, params := buf[j], string(buf[i+2:j])
				name := ""
				if final == '~' {
					name = tildeNames[strings.SplitN(params, ";", 2)[0]]
				} else if strings.IndexByte("ABCDHFZ", final) >= 0 || (strings.IndexByte("PQRS", final) >= 0 && buf[i+1] == 'O') {
					name = csiNames[final]
				}
				if name != "" {
					keys = append(keys, name)
				}
				i = j + 1
				continue
			}
			keys = append(keys, "esc") // Escape and a letter (Alt+letter): the Escape on its own
			i++
			continue
		}
		if b < 0x80 {
			if b < 32 || b == 127 {
				keys = append(keys, ctrlKey(rune(b)))
			} else {
				keys = append(keys, string(rune(b)))
			}
			i++
			continue
		}
		size := 1
		switch {
		case b >= 0xc0 && b < 0xe0:
			size = 2
		case b >= 0xe0 && b < 0xf0:
			size = 3
		case b >= 0xf0 && b < 0xf8:
			size = 4
		}
		if i+size > n {
			if !flush {
				break
			}
			i = n
			continue
		}
		if utf8.Valid(buf[i : i+size]) { // (a character that does not decode is dropped, like Python does)
			r, _ := utf8.DecodeRune(buf[i : i+size])
			keys = append(keys, string(r))
		}
		i += size
	}
	return keys, append([]byte(nil), buf[i:]...)
}

// winKey is the key of a key press of the Windows console: the character it made (or 0) and its virtual key code.
func winKey(ch rune, vk uint16) string {
	if ch != 0 {
		return ctrlKey(ch)
	}
	switch vk {
	case 0x26:
		return "up"
	case 0x28:
		return "down"
	case 0x25:
		return "left"
	case 0x27:
		return "right"
	case 0x24:
		return "home"
	case 0x23:
		return "end"
	case 0x21:
		return "pgup"
	case 0x22:
		return "pgdn"
	case 0x2e:
		return "del"
	case 0x2d:
		return "ins"
	case 0x70, 0x71, 0x72, 0x73, 0x74:
		return "f" + strconv.Itoa(int(vk)-0x6f)
	}
	return ""
}
