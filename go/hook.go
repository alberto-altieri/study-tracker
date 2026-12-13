//go:build studylogtest

// The test hook of the console look, the same as the one of the C edition (tests/c_hook.c): built only with
// "go build -tags studylogtest", and only active with the environment variable STUDY_LOG_TEST=1 (and
// STUDY_LOG_NOW=<seconds since 1970> for a fixed clock). The tests send one command per line and compare what this
// program draws and saves with the Python edition. Every command is answered with "OK <quit> <tab> <dialog>":
//
//	now S | size W H | depth N | ascii 0/1 | key NAME | text TEXT | tick | frame
//	lexical PATH | bytes HEX FLUSH | winkey CHAR VK STATE NAME | repr NUMBER

package main

import (
	"bufio"
	"encoding/hex"
	"fmt"
	"os"
	"strconv"
	"strings"
	"unicode/utf8"
)

var hookKeys = []string{"enter", "tab", "btab", "bs", "esc", "up", "down", "left", "right", "home", "end", "pgup", "pgdn",
	"ins", "del", "f1", "f2", "f3", "f4", "f5", "ctrl-a", "ctrl-c", "ctrl-d", "ctrl-e", "ctrl-k", "ctrl-l", "ctrl-s", "ctrl-u",
	"ctrl-w"}

// hookKey: the key a name in a command stands for ("space" is the space bar), or false.
func hookKey(name string) (string, bool) {
	if name == "space" {
		return " ", true
	}
	if indexOf(hookKeys, name) >= 0 {
		return name, true
	}
	if utf8.RuneCountInString(name) == 1 {
		return name, true
	}
	return "", false
}

// keyLabel: how a key is written in an answer.
func keyLabel(k string) string {
	switch k {
	case " ":
		return "space"
	case "\x00":
		return "nul"
	}
	return k
}

func init() {
	hookMain = func(path string) int {
		if now, err := strconv.ParseFloat(os.Getenv("STUDY_LOG_NOW"), 64); err == nil {
			fixed := now
			nowFunc = func() float64 { return fixed }
		}
		app, err := newApp(path, 24, false, 120, 34)
		if err != nil {
			fmt.Fprintln(os.Stderr, err.Error())
			return 1
		}
		screen := &Screen{colours: newColours(24)}
		in := bufio.NewReaderSize(os.Stdin, 1<<16)
		out := bufio.NewWriter(os.Stdout)
		for {
			line, err := in.ReadString('\n')
			if err != nil && line == "" {
				return 0
			}
			line = strings.TrimRight(line, "\r\n")
			cmd, arg, _ := strings.Cut(line, " ")
			switch cmd {
			case "now":
				if v, err := strconv.ParseFloat(strings.TrimSpace(arg), 64); err == nil {
					fixed := v
					nowFunc = func() float64 { return fixed }
				}
			case "size":
				var w, h int
				if n, _ := fmt.Sscanf(arg, "%d %d", &w, &h); n == 2 {
					app.w, app.h = w, h
					screen.forget()
				}
			case "depth":
				app.depth, _ = strconv.Atoi(strings.TrimSpace(arg))
				app.th = themeFor(app.depth)
				screen.colours = newColours(app.depth)
				screen.forget()
			case "ascii":
				app.ascii = strings.TrimSpace(arg) == "1"
				screen.ascii = app.ascii
				screen.forget()
			case "key":
				if k, ok := hookKey(arg); ok {
					app.onKey(k)
				} else {
					fmt.Fprintf(out, "BAD KEY %s\n", arg)
				}
			case "text":
				for _, r := range arg {
					app.onKey(string(r))
				}
			case "tick":
				app.checkDisk()
			case "frame":
				drawn := screen.draw(app.draw())
				fmt.Fprintf(out, "TITLE %s\nFRAME %d\n%s\n", app.windowTitle(), len(drawn), drawn)
			case "lexical": // a typed path, tidied like pathlib does
				fmt.Fprintf(out, "LEX %s\n", pathTidy(arg, false))
			case "bytes": // raw terminal bytes as hex, then 1 when nothing more is coming
				digits, flush, _ := strings.Cut(arg, " ")
				raw, _ := hex.DecodeString(digits)
				keys, rest := parseKeys(raw, strings.TrimSpace(flush) == "1")
				fmt.Fprint(out, "KEYS")
				for _, k := range keys {
					fmt.Fprint(out, " "+keyLabel(k))
				}
				fmt.Fprintf(out, "\nREST %x\n", rest)
			case "winkey": // a Windows key press (character, virtual key, shift state) and the key it must give
				var ch, vk, state uint
				var want string
				fmt.Sscanf(arg, "%d %d %d %s", &ch, &vk, &state, &want)
				k, ok := hookKey(want)
				got := winKey(rune(ch), uint16(vk))
				fmt.Fprintf(out, "WINKEY %d\n", map[bool]int{true: 1, false: 0}[ok && got == k])
			case "repr": // a number written the way Python's repr() writes it
				v, _ := strconv.ParseFloat(strings.TrimSpace(arg), 64)
				fmt.Fprintf(out, "REPR %s\n", floatRepr(v))
			}
			modal := 0
			if app.modal != nil {
				modal = app.modal.kind()
			}
			fmt.Fprintf(out, "OK %d %d %d\n", map[bool]int{true: 1, false: 0}[app.quit], app.tab, modal)
			out.Flush()
			if app.quit {
				return 0
			}
		}
	}
}
