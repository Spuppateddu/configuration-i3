#!/usr/bin/env python3
# The two X11 tricks behind the layer desktop (layers.py), in plain ctypes so it
# needs no package beyond libX11 and libXext, which every X session already has.
#
#   click-through: an empty INPUT shape on the client window and on i3's frame
#                  around it. The window is still drawn, but the X server sends
#                  every click to whatever is below it.
#   inactive:      the _I3_LAYER_INACTIVE property (CARDINAL 1) on both. Nothing
#                  reads it now (the other layers stay opaque); to fade them, put
#                  "80:_I3_LAYER_INACTIVE@:32c = 1" first in picom's opacity-rule.
#
# Both go on the frame as well as the client: the frame is what holds the border
# and title bar, and picom may look at either window depending on the rule.
#
# It also makes the "void" window (create_void): no pixels and no input (empty
# bounding and input shapes, on the frame too: set_invisible). Opacity 0 alone
# is not enough: when picom unredirects for a fullscreen game nothing is
# composited, and i3's 75x50 minimum size showed it as a black box.
# On an empty layer layers.py gives it the focus, because focusing the
# workspace itself makes i3 draw every window on it in the focused colour.
# It lives as long as this X connection: the daemon's exit takes it away.
#
# By hand, to try it on one window:
#   layers_x11.py clickthrough <window_id> on|off
#   layers_x11.py inactive     <window_id> on|off
import ctypes
import sys
from ctypes import (CFUNCTYPE, POINTER, Structure, byref, c_char_p, c_int,
                    c_long, c_uint, c_ulong, c_void_p)

SHAPE_BOUNDING = 0
SHAPE_INPUT = 2
SHAPE_SET = 0
UNSORTED = 0
XA_CARDINAL = 6
PROP_MODE_REPLACE = 0
INACTIVE_ATOM = b"_I3_LAYER_INACTIVE"
VOID_CLASS = b"i3rc-layer-void"
XA_STRING, XA_WM_NAME, XA_WM_CLASS = 31, 39, 67

Window = c_ulong
Atom = c_ulong


class XErrorEvent(Structure):
    _fields_ = [("type", c_int), ("display", c_void_p), ("resourceid", c_ulong),
                ("serial", c_ulong), ("error_code", ctypes.c_ubyte),
                ("request_code", ctypes.c_ubyte), ("minor_code", ctypes.c_ubyte)]


ERROR_HANDLER = CFUNCTYPE(c_int, c_void_p, POINTER(XErrorEvent))


# A window can close between the i3 event and our call: BadWindow then is normal
# and must not kill the daemon (Xlib's default handler calls exit()).
@ERROR_HANDLER
def _ignore_errors(_dpy, _err):
    return 0


class X11:
    def __init__(self):
        self.x = ctypes.CDLL("libX11.so.6")
        self.xext = ctypes.CDLL("libXext.so.6")
        x, xe = self.x, self.xext

        x.XOpenDisplay.argtypes = [c_char_p]
        x.XOpenDisplay.restype = c_void_p
        x.XQueryTree.argtypes = [c_void_p, Window, POINTER(Window), POINTER(Window),
                                 POINTER(POINTER(Window)), POINTER(c_uint)]
        x.XQueryTree.restype = c_int
        x.XFree.argtypes = [c_void_p]
        x.XInternAtom.argtypes = [c_void_p, c_char_p, c_int]
        x.XInternAtom.restype = Atom
        x.XChangeProperty.argtypes = [c_void_p, Window, Atom, Atom, c_int, c_int,
                                      c_void_p, c_int]
        x.XDeleteProperty.argtypes = [c_void_p, Window, Atom]
        x.XFlush.argtypes = [c_void_p]
        x.XSync.argtypes = [c_void_p, c_int]
        x.XDefaultRootWindow.argtypes = [c_void_p]
        x.XDefaultRootWindow.restype = Window
        x.XCreateSimpleWindow.argtypes = [c_void_p, Window, c_int, c_int, c_uint, c_uint,
                                          c_uint, c_ulong, c_ulong]
        x.XCreateSimpleWindow.restype = Window
        x.XMapWindow.argtypes = [c_void_p, Window]
        x.XSetErrorHandler.argtypes = [ERROR_HANDLER]
        x.XSetErrorHandler.restype = c_void_p
        xe.XShapeCombineRectangles.argtypes = [c_void_p, Window, c_int, c_int, c_int,
                                               c_void_p, c_int, c_int, c_int]
        xe.XShapeCombineMask.argtypes = [c_void_p, Window, c_int, c_int, c_int,
                                         c_ulong, c_int]

        self.dpy = x.XOpenDisplay(None)
        if not self.dpy:
            raise RuntimeError("cannot open the X display")
        x.XSetErrorHandler(_ignore_errors)
        self.atom = x.XInternAtom(self.dpy, INACTIVE_ATOM, 0)

    def frame_of(self, win):
        """i3 reparents every client into its own frame window: that is the parent."""
        root, parent = Window(), Window()
        children, n = POINTER(Window)(), c_uint()
        if not self.x.XQueryTree(self.dpy, win, byref(root), byref(parent),
                                 byref(children), byref(n)):
            return 0
        if children:
            self.x.XFree(children)
        return 0 if parent.value == root.value else parent.value

    def _both(self, win):
        return [w for w in (win, self.frame_of(win)) if w]

    def set_click_through(self, win, on):
        for w in self._both(win):
            if on:
                self.xext.XShapeCombineRectangles(self.dpy, w, SHAPE_INPUT, 0, 0,
                                                  None, 0, SHAPE_SET, UNSORTED)
            else:
                # A None mask puts the default input shape back: the whole window.
                self.xext.XShapeCombineMask(self.dpy, w, SHAPE_INPUT, 0, 0, 0, SHAPE_SET)

    def set_inactive(self, win, on):
        one = c_long(1)
        for w in self._both(win):
            if on:
                self.x.XChangeProperty(self.dpy, w, self.atom, XA_CARDINAL, 32,
                                       PROP_MODE_REPLACE, byref(one), 1)
            else:
                self.x.XDeleteProperty(self.dpy, w, self.atom)

    def create_void(self):
        """A mapped 1x1 window with class i3rc-layer-void: invisible (picom
        opacity 0) and click-through. Returns its X id."""
        x = self.x
        win = x.XCreateSimpleWindow(self.dpy, x.XDefaultRootWindow(self.dpy),
                                    0, 0, 1, 1, 0, 0, 0)
        name = VOID_CLASS
        x.XChangeProperty(self.dpy, win, XA_WM_NAME, XA_STRING, 8, PROP_MODE_REPLACE,
                          name, len(name))
        cls = VOID_CLASS + b"\0" + VOID_CLASS + b"\0"
        x.XChangeProperty(self.dpy, win, XA_WM_CLASS, XA_STRING, 8, PROP_MODE_REPLACE,
                          cls, len(cls))
        opacity = x.XInternAtom(self.dpy, b"_NET_WM_WINDOW_OPACITY", 0)
        zero = c_long(0)
        x.XChangeProperty(self.dpy, win, opacity, XA_CARDINAL, 32, PROP_MODE_REPLACE,
                          byref(zero), 1)
        self.xext.XShapeCombineRectangles(self.dpy, win, SHAPE_INPUT, 0, 0,
                                          None, 0, SHAPE_SET, UNSORTED)
        x.XMapWindow(self.dpy, win)
        x.XSync(self.dpy, 0)
        return win

    def set_invisible(self, win):
        """Empty BOUNDING shape on the client and its frame: no pixel of it is
        ever drawn, with or without a compositor. It can still hold the focus."""
        for w in self._both(win):
            self.xext.XShapeCombineRectangles(self.dpy, w, SHAPE_BOUNDING, 0, 0,
                                              None, 0, SHAPE_SET, UNSORTED)

    def flush(self):
        self.x.XFlush(self.dpy)

    def sync(self):
        self.x.XSync(self.dpy, 0)


def main(argv):
    usage = "usage: layers_x11.py clickthrough|inactive <window_id> on|off"
    if len(argv) != 3 or argv[0] not in ("clickthrough", "inactive") \
            or argv[2] not in ("on", "off"):
        print(usage, file=sys.stderr)
        return 2
    try:
        win = int(argv[1], 0)
    except ValueError:
        print(usage, file=sys.stderr)
        return 2
    x11 = X11()
    on = argv[2] == "on"
    if argv[0] == "clickthrough":
        x11.set_click_through(win, on)
    else:
        x11.set_inactive(win, on)
    x11.sync()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
