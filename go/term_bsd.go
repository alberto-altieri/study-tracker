//go:build darwin || freebsd || netbsd || openbsd || dragonfly

package main

import (
	"syscall"
	"unsafe"
)

const (
	ioctlGetTermios      = syscall.TIOCGETA
	ioctlSetTermiosDrain = syscall.TIOCSETAW // like tcsetattr(TCSADRAIN)
)

// flushInput drops keys that were typed but not read (tcflush(TCIFLUSH)).
func flushInput() {
	what := int32(1) // FREAD
	ioctl(0, syscall.TIOCFLUSH, unsafe.Pointer(&what))
}
