// The console look: the colours, the big seven-segment digits, the thin stopwatch and the small charts.

package main

import (
	"math"
	"strconv"
	"strings"
)

// Theme: light text and a little colour on a pure black screen, like a console window (colours are 0xRRGGBB).
type Theme struct {
	Bg, Text, Title, Soft, Faint, Line, Accent, Sel, Ghost int32
	Ok, Warn, Hot, OkBg, WarnBg, HotBg, Chart, None        int32
	Heat                                                   [5]int32
	Palette                                                [8]int32
}

var themeBlack = Theme{Bg: 0x000000, Text: 0xe6e6e6, Title: 0xffffff, Soft: 0xa8a8a8, Faint: 0x5e5e5e, Line: 0x707070,
	Accent: 0xffb000, Sel: 0x262626, Ghost: 0x222222, Ok: 0x7fe0a8, Warn: 0xffcf5a, Hot: 0xff9c94, OkBg: 0x0c2a1b,
	WarnBg: 0x2b2205, HotBg: 0x3a100f, Chart: 0x3fa66b, None: 0x8a8a8a,
	Heat:    [5]int32{0x1c1c1c, 0x2f8a58, 0x37a068, 0x4fc080, 0xa8f0c6},
	Palette: [8]int32{0x4a8fd6, 0xd9742f, 0x1aa38c, 0xbd8a10, 0xd4649c, 0x4f9e38, 0x8f78d6, 0xda585c}}

// themeFor: a terminal with 16 colours cannot show subtle greys or tints, so there the subjects get eight colours it
// really has, the pace labels lose their tint and the row you are on is marked by its bar alone.
func themeFor(depth int) *Theme {
	if depth != 16 {
		return &themeBlack
	}
	t := themeBlack
	t.Ok, t.Warn, t.Hot, t.OkBg, t.WarnBg, t.HotBg, t.Sel, t.Chart = 0x00ff00, 0xffff00, 0xff0000, 0, 0, 0, 0, 0x00cd00
	t.Heat = [5]int32{0x7f7f7f, 0x00cd00, 0x00cd00, 0x00ff00, 0x00ff00}
	t.Palette = [8]int32{0x5c5cff, 0xcdcd00, 0x00cdcd, 0xffff00, 0xff00ff, 0x00ff00, 0xcd00cd, 0xff0000}
	return &t
}

// subject is the colour of a subject colour number, or the colour of "no subject".
func (th *Theme) subject(index int, ok bool) int32 {
	if !ok {
		return th.None
	}
	return th.Palette[floorMod(int64(index), 8)]
}

// ---- big digits in the style of a seven-segment display -------------------------------------------------------
//
// A digit is drawn with half blocks, so a "pixel" is one column wide and half a row tall: about square, because a
// character is about twice as tall as it is wide. A digit that is size rows tall has 2 * size pixel rows.
//      a
//    f   b
//      g
//    e   c
//      d

var segments = map[byte]string{'0': "abcdef", '1': "bc", '2': "abged", '3': "abgcd", '4': "fgbc", '5': "afgcd",
	'6': "afgedc", '7': "abc", '8': "abcdefg", '9': "abcdfg"}

const full = "█"

func digitWidth(size int) int { return int(halfUp(float64(size) * 1.1)) }
func stroke(size int) int     { return max(2, int(halfUp(DigitWeight/100.0*2*float64(size)))) }
func colonWidth(size int) int { return stroke(size) }

func digitGap(size int) int {
	g := 1
	if size >= 9 {
		g++
	}
	if size >= 19 {
		g++
	}
	return g
}

// clockWidth is the columns of a readout like 01:25:09 in digits that are size rows tall.
func clockWidth(size int, text string) int {
	sum := 0
	for i := 0; i < len(text); i++ {
		if text[i] == ':' {
			sum += colonWidth(size)
		} else {
			sum += digitWidth(size)
		}
	}
	return sum + digitGap(size)*(len(text)-1)
}

// digitPixels: one digit or colon as rows of on/off, two for every row of text. With litOnly false every segment is
// on: that is the unlit display behind the digit.
func digitPixels(ch byte, size int, litOnly bool) [][]bool {
	h, t := 2*size, stroke(size)
	grid := func(w int) [][]bool {
		g := make([][]bool, h)
		for i := range g {
			g[i] = make([]bool, w)
		}
		return g
	}
	if ch == ':' {
		g := grid(t)
		for _, top := range []int{h/4 - t/2, 3*h/4 - t/2} {
			for r := top; r < top+t; r++ {
				for c := 0; c < t; c++ {
					g[r][c] = true
				}
			}
		}
		return g
	}
	w := digitWidth(size)
	mid := (h - t) / 2
	g := grid(w)
	on := "abcdefg"
	if litOnly {
		on = segments[ch]
	}
	paint := func(c0, c1, r0, r1 int) {
		for r := r0; r < r1; r++ {
			for c := c0; c < c1; c++ {
				g[r][c] = true
			}
		}
	}
	has := func(s byte) bool { return strings.IndexByte(on, s) >= 0 }
	if has('a') {
		paint(1, w-1, 0, t)
	}
	if has('g') {
		paint(1, w-1, mid, mid+t)
	}
	if has('d') {
		paint(1, w-1, h-t, h)
	}
	if has('f') {
		paint(0, t, t, mid)
	}
	if has('b') {
		paint(w-t, w, t, mid)
	}
	if has('e') {
		paint(0, t, mid+t, h-t)
	}
	if has('c') {
		paint(w-t, w, mid+t, h-t)
	}
	return g
}

// pixelCell puts the character for two pixels, one above the other: each is 0 (off), 1 (lit) or 2 (unlit).
func pixelCell(cv *Canvas, x, y, top, low int, colours [3]int32, bg int32) {
	switch {
	case top == 0 && low == 0:
	case top == low:
		cv.PutBA(x, y, full, colours[top], bg, 0)
	case low == 0:
		cv.PutBA(x, y, "▀", colours[top], bg, 0)
	case top == 0:
		cv.PutBA(x, y, "▄", colours[low], bg, 0)
	case top == 1: // one half lit and the other one not
		cv.PutBA(x, y, "▀", colours[1], colours[2], 0)
	default:
		cv.PutBA(x, y, "▄", colours[1], colours[2], 0)
	}
}

// drawClock draws a big readout. The segments that are off are drawn faintly in ghost, like on a real display.
func drawClock(cv *Canvas, x, y int, text string, size int, fg, ghost int32) {
	colours := [3]int32{NC, fg, ghost}
	for i := 0; i < len(text); i++ {
		ch := text[i]
		lit := digitPixels(ch, size, true)
		var back [][]bool
		if ghost != NC && ch != ':' {
			back = digitPixels(ch, size, false)
		}
		w := len(lit[0])
		for r := 0; r < size; r++ {
			for c := 0; c < w; c++ {
				var pair [2]int
				for k, row := range []int{2 * r, 2*r + 1} {
					if lit[row][c] {
						pair[k] = 1
					} else if back != nil && back[row][c] {
						pair[k] = 2
					}
				}
				pixelCell(cv, x+c, y+r, pair[0], pair[1], colours, NC)
			}
		}
		x += w + digitGap(size)
	}
}

// ---- a stopwatch of thin lines: its outline shows the state, its hand goes once round in an hour ----------------

func stopwatchWidth(rows int) int { return 2*rows - 1 }

type handCell struct {
	dx, dy int
	ch     string
}

// joinChar is the thin line character that joins a cell to two of its neighbours.
// hourTenths is Python's int(seconds) % 3600: where the hand points, in tenths of a degree, exact for any size.
func hourTenths(seconds float64) int {
	if seconds != seconds || math.IsInf(seconds, 0) {
		return 0
	}
	r := math.Mod(math.Trunc(seconds), 3600) // exact: the remainder of two doubles is always a double
	if r < 0 {
		r += 3600
	}
	return int(r)
}

func joinChar(a, b byte) string {
	if a > b {
		a, b = b, a
	}
	switch string([]byte{a, b}) {
	case "LR":
		return "─"
	case "DU":
		return "│"
	case "LU":
		return "┘"
	case "DL":
		return "┐"
	case "RU":
		return "└"
	}
	return "┌" // R and D
}

var opposite = map[byte]byte{'L': 'R', 'R': 'L', 'U': 'D', 'D': 'U'}

// handCells is the hand, counted from the middle of the stopwatch: a thin staircase of line characters that points to
// the time on the chronometer and takes an hour to go once round (0:00 is 12, 0:15 is 3, 0:30 is 6 and 0:45 is 9).
// A step walks along the grid, one cell sideways or one cell up or down, whichever keeps it closest to the straight
// line. Where the hand points to 12, 3, 6 or 9 it is one straight line.
func handCells(rows int, seconds float64) []handCell {
	reach := math.Min(float64(stopwatchWidth(rows)-2)/2.0, float64(rows)-2.0) - 2.5
	s, c := sinCosTenths(hourTenths(seconds))
	// rounded to a billionth, so that the shape does not depend on the last digit of the sine of this computer
	across := math.Floor(reach*s*1e9+0.5) / 1e9
	down := math.Floor(-reach*c/2.0*1e9+0.5) / 1e9
	ax, ay := math.Abs(across), math.Abs(down)
	sideways, vertical := 0, 0
	var moves []byte
	for i := 0; i < int(ax+0.5)+int(ay+0.5); i++ {
		if ay < 1e-9 || (ax > 1e-9 && (float64(sideways)+0.5)/ax < (float64(vertical)+0.5)/ay) {
			sideways++
			if across > 0 {
				moves = append(moves, 'R')
			} else {
				moves = append(moves, 'L')
			}
		} else {
			vertical++
			if down > 0 {
				moves = append(moves, 'D')
			} else {
				moves = append(moves, 'U')
			}
		}
	}
	var cells []handCell
	dx, dy := 0, 0
	for i, move := range moves {
		switch move {
		case 'R':
			dx++
		case 'L':
			dx--
		case 'D':
			dy++
		default:
			dy--
		}
		ahead := move
		if i+1 < len(moves) {
			ahead = moves[i+1]
		}
		cells = append(cells, handCell{dx, dy, joinChar(opposite[move], ahead)})
	}
	return cells
}

// drawStopwatch draws a square stopwatch: a thin frame, a mark in the middle of each side, one hand and a dot in the
// centre. rows is made odd (so that there is a middle row). Returns the columns and rows it took.
func drawStopwatch(cv *Canvas, x, y, rows int, outline, hand int32, seconds float64) (int, int) {
	rows -= 1 - rows%2
	width := stopwatchWidth(rows)
	midX, midY := width/2, rows/2
	cv.Put(x, y, "┌"+strings.Repeat("─", width-2)+"┐", outline)
	cv.Put(x, y+rows-1, "└"+strings.Repeat("─", width-2)+"┘", outline)
	cv.VLine(x, y+1, rows-2, "│", outline)
	cv.VLine(x+width-1, y+1, rows-2, "│", outline)
	cv.Put(x+midX, y, "┬", outline)
	cv.Put(x+midX, y+rows-1, "┴", outline)
	cv.Put(x, y+midY, "├", outline)
	cv.Put(x+width-1, y+midY, "┤", outline)
	for _, h := range handCells(rows, seconds) {
		cv.Put(x+midX+h.dx, y+midY+h.dy, h.ch, hand)
	}
	cv.Put(x+midX, y+midY, "●", hand)
	return width, rows
}

// ---- small pieces: meters, bars, charts -------------------------------------------------------------------------

var levelGlyphs = []string{"·", "░", "▒", "▓", "█"}

// meter is a horizontal bar; the unfilled part is light shading.
func meter(cv *Canvas, x, y, w int, fraction float64, fg, track int32) {
	if w <= 0 {
		return
	}
	halves := halfUp(pyMax(0, pyMin(1, fraction)) * float64(w) * 2)
	fullCells, half := int(halves/2), halves%2
	cv.Put(x, y, strings.Repeat("░", w), track)
	cv.Put(x, y, strings.Repeat(full, fullCells), fg)
	if half != 0 && fullCells < w {
		cv.Put(x+fullCells, y, "▌", fg)
	}
}

// axisLabel: 0, 15m, 30m, 1h, 1.5h, 2h ... the labels the web editions put on their scale.
func axisLabel(v int64) string {
	switch {
	case v == 0:
		return "0"
	case v < 3600:
		return strconv.FormatInt(v/60, 10) + "m"
	}
	return strconv.FormatFloat(float64(v)/3600.0, 'g', 6, 64) + "h"
}

// chartScale is the step between the lines of the scale, and the top of the scale. A file edited by hand can hold
// any length: past a million years the scale stops (the bars are cut at the top), and its steps grow so that there
// are at most 40 lines.
func chartScale(biggest float64) (int64, float64) {
	biggest = pyMin(biggest, 1e15)
	step := int64(1800000)
	for _, v := range []int64{900, 1800, 3600, 7200, 18000, 36000, 72000, 180000, 360000, 720000} {
		if biggest/float64(v) <= 4 {
			step = v
			break
		}
	}
	for biggest/float64(step) > 40 {
		step *= 10
	}
	return step, math.Max(2, math.Ceil(biggest/float64(step))) * float64(step)
}

func rjust(s string, n int) string {
	if len(s) >= n {
		return s
	}
	return strings.Repeat(" ", n-len(s)) + s
}

// barChart draws vertical bars of study time with a scale on the left and labels underneath, in w columns and h rows
// (scale and labels included). colour NC means the chart colour. Returns the rows left for the bars.
func barChart(cv *Canvas, x, y, w, h int, items []Bar, th *Theme, colour int32, values bool) int {
	plot := h - 2 // the labels take the last row, the baseline the one before
	if plot < 3 || w < 12 || len(items) == 0 {
		return 0
	}
	biggest := 0.0
	for _, it := range items {
		biggest = pyMax(biggest, it.Sec)
	}
	step, top := chartScale(biggest)
	aw := 5
	room := w - aw
	if len(items) > room {
		items = items[len(items)-room:]
	}
	slot := room / len(items)
	gap := 0
	if slot >= 3 {
		gap = 1
	}
	limit := 99
	if len(items) <= 12 {
		limit = 10
	} else if len(items) <= 31 {
		limit = 4
	}
	bw := max(1, min(slot-gap, limit))
	left := x + aw + (room-slot*len(items))/2
	span := slot * len(items)
	cv.VLine(x+aw-1, y, plot, "│", th.Faint) // the scale: a line with ticks and labels
	cv.Put(x+aw-1, y+plot, "└"+strings.Repeat("─", room), th.Faint)
	cv.Put(x, y+plot, rjust("0", aw-2), th.Soft)
	for v := step; float64(v) <= top; v += step {
		row := y + plot - int(halfUp(float64(v)/top*float64(plot)))
		cv.Put(left, row, strings.Repeat("·", span), th.Faint)
		cv.Put(x, row, rjust(axisLabel(v), aw-2), th.Soft)
		cv.Put(x+aw-1, row, "┤", th.Faint)
	}
	ink := th.Chart
	if colour != NC {
		ink = colour
	}
	centreEnd := -99
	for i, item := range items {
		bx := left + i*slot + (slot-bw)/2
		level := halfUp(pyMin(item.Sec, top) / top * float64(plot) * 2)
		if item.Sec > 0 {
			level = max(1, level)
		}
		for r := int64(0); r < level/2; r++ {
			cv.Put(bx, y+plot-1-int(r), strings.Repeat(full, bw), ink)
		}
		if level%2 != 0 {
			cv.Put(bx, y+plot-1-int(level/2), strings.Repeat("▄", bw), ink)
		}
		if values && slot >= 8 && item.Sec > 0 {
			text := dur(item.Sec)
			above := y + plot - 1 - int((level+1)/2)
			cv.Put(left+i*slot+fd(slot-len(text), 2), max(y, above), text, th.Text)
		}
		label := item.Label
		if label != "" && slot < len(label)+1 && len(items) <= 12 {
			label = label[:max(1, slot-1)] // narrow bars: Mon becomes M
		}
		if label != "" {
			lx := left + i*slot + fd(slot-len(label), 2)
			lx = max(x+aw, min(lx, x+w-len(label)))
			if lx > centreEnd {
				cv.Put(lx, y+plot+1, label, th.Soft)
				centreEnd = lx + len(label)
			}
		}
	}
	return plot
}
