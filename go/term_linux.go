//go:build linux

package main

import (
	"runtime"
	"syscall"
)

const (
	ioctlGetTermios      = syscall.TCGETS
	ioctlSetTermiosDrain = syscall.TCSETS // (only the input flags change, so there is no output to wait for)
)

// flushInput drops keys that were typed but not read (tcflush(TCIFLUSH)), so they do not land in the shell.
func flushInput() {
	request := uintptr(0x540b) // TCFLSH: its number depends on the processor, and Go's syscall does not always have it
	switch runtime.GOARCH {
	case "mips", "mipsle", "mips64", "mips64le":
		request = 0x5407
	case "ppc64", "ppc64le":
		request = 0x2000741f
	}
	syscall.Syscall(syscall.SYS_IOCTL, 0, request, 0)
}
