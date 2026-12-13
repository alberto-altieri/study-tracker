//go:build windows

// The terminal on Windows: the console in virtual-terminal mode, keys read as console input events.

package main

import (
	"os"
	"os/signal"
	"syscall"
	"time"
	"unsafe"
)

var (
	kernel32             = syscall.NewLazyDLL("kernel32.dll")
	procSetConsoleMode   = kernel32.NewProc("SetConsoleMode")
	procReadConsoleInput = kernel32.NewProc("ReadConsoleInputW")
	procGetBufferInfo    = kernel32.NewProc("GetConsoleScreenBufferInfo")
	procGetProcessList   = kernel32.NewProc("GetConsoleProcessList")
)

func setConsoleMode(h syscall.Handle, mode uint32) bool {
	ok, _, _ := procSetConsoleMode.Call(uintptr(h), uintptr(mode))
	return ok != 0
}

func isTerminal(fd int) bool {
	var mode uint32
	h := syscall.Stdin
	if fd == 1 {
		h = syscall.Stdout
	}
	return syscall.GetConsoleMode(h, &mode) == nil
}

// inputRecord is an INPUT_RECORD holding a KEY_EVENT_RECORD (20 bytes).
type inputRecord struct {
	eventType uint16
	_         uint16
	keyDown   int32
	repeat    uint16
	vk        uint16
	scan      uint16
	char      uint16
	state     uint32
}

type Terminal struct {
	savedIn, savedOut uint32
	on, gone          bool
	input             chan []string // keys, or nothing when the window changed its size
	signals           chan os.Signal
	stopped           os.Signal
}

func openTerminal() (*Terminal, error) {
	t := &Terminal{input: make(chan []string, 64), signals: make(chan os.Signal, 8)}
	if syscall.GetConsoleMode(syscall.Stdout, &t.savedOut) != nil || syscall.GetConsoleMode(syscall.Stdin, &t.savedIn) != nil {
		return nil, errorText("This window is not a console that Study Log can draw in. Start it from a command prompt, " +
			"PowerShell or Windows Terminal window.")
	}
	// processed output + virtual terminal; and no wrapping to the next row at the end of a row (the last cell of the
	// last row can be written without the window scrolling)
	if !setConsoleMode(syscall.Stdout, (t.savedOut|0x0005)&^0x0002) {
		return nil, errorText("This console cannot show colours. Study Log needs Windows 10 or newer, ideally in Windows Terminal.")
	}
	// keys come as events: no line editing, no echo, no Ctrl+C handling, no mouse selection; size changes are reported
	setConsoleMode(syscall.Stdin, (t.savedIn|0x0080|0x0008)&^(0x0001|0x0002|0x0004|0x0010|0x0040|0x0200))
	signal.Notify(t.signals, os.Interrupt, syscall.SIGTERM)
	t.on = true
	go t.read()
	t.write(enterSeq)
	return t, nil
}

// read turns console input events into keys, in the background.
func (t *Terminal) read() {
	var high uint16 // the first half of a character outside the basic plane
	for {
		var rec inputRecord
		var got uint32
		ok, _, _ := procReadConsoleInput.Call(uintptr(syscall.Stdin), uintptr(unsafe.Pointer(&rec)), 1, uintptr(unsafe.Pointer(&got)))
		if ok == 0 {
			close(t.input)
			return
		}
		if got == 0 {
			continue
		}
		if rec.eventType == 0x0004 { // WINDOW_BUFFER_SIZE_EVENT
			t.input <- nil
			continue
		}
		if rec.eventType != 0x0001 || rec.keyDown == 0 {
			continue
		}
		ch, key := rec.char, ""
		switch {
		case ch >= 0xd800 && ch < 0xdc00:
			high = ch
			continue
		case ch >= 0xdc00 && ch < 0xe000:
			r := rune(0xfffd)
			if high != 0 {
				r = 0x10000 + (rune(high)-0xd800)<<10 + (rune(ch) - 0xdc00)
			}
			key, high = string(r), 0
		case rec.vk == 0x09 && rec.state&0x0010 != 0: // Shift+Tab
			key = "btab"
		default:
			key = winKey(rune(ch), rec.vk)
		}
		if key != "" { // a key that is held down can arrive as one event with a repeat count
			n := max(1, min(int(rec.repeat), 32))
			keys := make([]string, n)
			for i := range keys {
				keys[i] = key
			}
			t.input <- keys
		}
	}
}

func (t *Terminal) restore() {
	if !t.on {
		return
	}
	t.on = false
	t.write(leaveSeq)
	setConsoleMode(syscall.Stdin, t.savedIn|0x0080) // (without this flag the quick-edit setting inside savedIn is ignored)
	setConsoleMode(syscall.Stdout, t.savedOut)
	signal.Stop(t.signals)
}

func (t *Terminal) write(s string) {
	if _, err := os.Stdout.WriteString(s); err != nil {
		t.gone = true
	}
}

type coord struct{ x, y int16 }

func (t *Terminal) size() (int, int) {
	var info struct {
		size, cursor             coord
		attributes               uint16
		left, top, right, bottom int16
		maximum                  coord
	}
	ok, _, _ := procGetBufferInfo.Call(uintptr(syscall.Stdout), uintptr(unsafe.Pointer(&info)))
	if ok == 0 {
		return 80, 24
	}
	return int(info.right-info.left) + 1, int(info.bottom-info.top) + 1
}

func (t *Terminal) keys(wait time.Duration) ([]string, bool) {
	if t.gone {
		return nil, true
	}
	if wait > 250*time.Millisecond {
		wait = 250 * time.Millisecond // the console does not always tell about a change of its size: look now and then
	}
	timer := time.NewTimer(wait)
	defer timer.Stop()
	select {
	case keys, ok := <-t.input:
		if !ok {
			return []string{"ctrl-c"}, false
		}
		for { // take what else is waiting, so that a paste arrives at once
			select {
			case more, ok := <-t.input:
				if !ok {
					return append(keys, "ctrl-c"), false
				}
				keys = append(keys, more...)
				continue
			default:
			}
			return keys, false
		}
	case s := <-t.signals:
		t.stopped = s
		return nil, true
	case <-timer.C:
		return nil, false
	}
}

func (t *Terminal) quietStop() bool { return t.stopped == syscall.SIGTERM }

func (t *Terminal) title(text string) { t.write("\x1b]0;" + clean(text) + "\a") }

// onlyWindowUser: is this program alone in its console window? Then it was opened by a double click, and the window
// would close (unread) the moment the program ends.
func onlyWindowUser() bool {
	var who [2]uint32
	n, _, _ := procGetProcessList.Call(uintptr(unsafe.Pointer(&who[0])), 2)
	return n == 1
}
