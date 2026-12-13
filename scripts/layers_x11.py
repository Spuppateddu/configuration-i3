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
# i3 fights the frame's empty input shape: when a client gets an input shape
# (ours, the moment we set it) and on every move or resize of a floating window,
# i3 copies the client's shape onto the frame and adds the 3px border back. The
# border is the mouse resize handle, so a window of another layer could still be
# resized by it. So the daemon watches ShapeNotify on those frames
# (shape_events) and empties the input shape again each time i3 refills it.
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
SHAPE_NOTIFY_MASK = 1
UNSORTED = 0
XA_CARDINAL = 6
PROP_MODE_REPLACE = 0
INACTIVE_ATOM = b"_I3_LAYER_INACTIVE"
VOID_CLASS = b"i3rc-layer-void"
XA_STRING, XA_WM_NAME, XA_WM_CLASS = 31, 39, 67

Window = c_ulong
Atom = c_ulong


class XRectangle(Structure):
    _fields_ = [("x", ctypes.c_short), ("y", ctypes.c_short),
                ("width", ctypes.c_ushort), ("height", ctypes.c_ushort)]


class XShapeEvent(Structure):
    # Only the head of the struct: type, serial, send_event, display, window, kind.
    _fields_ = [("type", c_int), ("serial", c_ulong), ("send_event", c_int),
                ("display", c_void_p), ("window", Window), ("kind", c_int)]


class XEvent(ctypes.Union):
    # Xlib's XEvent is a union padded to 24 longs.
    _fields_ = [("type", c_int), ("shape", XShapeEvent), ("pad", c_long * 24)]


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
        x.XDestroyWindow.argtypes = [c_void_p, Window]
        x.XRaiseWindow.argtypes = [c_void_p, Window]
        x.XUnmapWindow.argtypes = [c_void_p, Window]
        x.XSetErrorHandler.argtypes = [ERROR_HANDLER]
        x.XSetErrorHandler.restype = c_void_p
        xe.XShapeCombineRectangles.argtypes = [c_void_p, Window, c_int, c_int, c_int,
                                               c_void_p, c_int, c_int, c_int]
        xe.XShapeCombineMask.argtypes = [c_void_p, Window, c_int, c_int, c_int,
                                         c_ulong, c_int]
        xe.XShapeQueryExtension.argtypes = [c_void_p, POINTER(c_int), POINTER(c_int)]
        xe.XShapeSelectInput.argtypes = [c_void_p, Window, c_ulong]
        xe.XShapeGetRectangles.argtypes = [c_void_p, Window, c_int, POINTER(c_int),
                                           POINTER(c_int)]
        xe.XShapeGetRectangles.restype = POINTER(XRectangle)
        x.XSetWindowBackground.argtypes = [c_void_p, Window, c_ulong]
        x.XConnectionNumber.argtypes = [c_void_p]
        x.XPending.argtypes = [c_void_p]
        x.XNextEvent.argtypes = [c_void_p, POINTER(XEvent)]

        self.dpy = x.XOpenDisplay(None)
        if not self.dpy:
            raise RuntimeError("cannot open the X display")
        x.XSetErrorHandler(_ignore_errors)
        self.atom = x.XInternAtom(self.dpy, INACTIVE_ATOM, 0)
        event_base, error_base = c_int(), c_int()
        xe.XShapeQueryExtension(self.dpy, byref(event_base), byref(error_base))
        self.shape_notify = event_base.value
        self.sealed = set()    # frames whose input shape must stay empty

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
        frame = self.frame_of(win)
        for w in (win, frame):
            if not w:
                continue
            if on:
                self.xext.XShapeCombineRectangles(self.dpy, w, SHAPE_INPUT, 0, 0,
                                                  None, 0, SHAPE_SET, UNSORTED)
            else:
                # A None mask puts the default input shape back: the whole window.
                self.xext.XShapeCombineMask(self.dpy, w, SHAPE_INPUT, 0, 0, 0, SHAPE_SET)
        if frame:
            # Watch the frame, so shape_events can undo i3 putting the border back.
            if on:
                self.sealed.add(frame)
            else:
                self.sealed.discard(frame)
            self.xext.XShapeSelectInput(self.dpy, frame, SHAPE_NOTIFY_MASK if on else 0)

    def _input_empty(self, win):
        n, order = c_int(), c_int()
        rects = self.xext.XShapeGetRectangles(self.dpy, win, SHAPE_INPUT,
                                              byref(n), byref(order))
        if rects:
            self.x.XFree(rects)
        return n.value == 0

    def fileno(self):
        """The X connection's socket, for select() next to the i3 one."""
        return self.x.XConnectionNumber(self.dpy)

    def shape_events(self):
        """Read every queued X event. A sealed frame whose input shape i3 has
        filled again (the border, after a move, a resize or our own change on
        the client) gets it emptied again. Our own change sends one more
        ShapeNotify, which finds it empty: no loop."""
        ev = XEvent()
        while self.x.XPending(self.dpy):
            self.x.XNextEvent(self.dpy, byref(ev))
            if ev.type != self.shape_notify or ev.shape.kind != SHAPE_INPUT:
                continue
            frame = ev.shape.window
            if frame in self.sealed and not self._input_empty(frame):
                self.xext.XShapeCombineRectangles(self.dpy, frame, SHAPE_INPUT, 0, 0,
                                                  None, 0, SHAPE_SET, UNSORTED)
        self.x.XFlush(self.dpy)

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

    def raise_frame(self, win):
        """Put the window's frame on top of its siblings, behind i3's back: i3
        has no "always on top", and puts its own order back at its next restack."""
        frame = self.frame_of(win)
        if frame:
            self.x.XRaiseWindow(self.dpy, frame)

    def set_black_background(self, win):
        """Give the client window, and every window inside it, a black background.

        Many apps (games, Wine, GL windows) have no background at all. Each time
        such a window gets a new picture (mapped again, resized by a fullscreen
        change, picom turning compositing back on) the X server fills it with
        whatever is on the screen at that moment, and waits for the app to
        paint. A frozen app never paints: every layer switch left one more copy
        of the screen in it, the bar many times over. With a background the
        server paints black first, by itself and before anyone else, so a live
        app paints over it as before and a frozen one is just black."""
        todo, seen = [win], 0
        while todo and seen < 500:
            w = todo.pop()
            seen += 1
            # Opaque black on a 32-bit (ARGB) window too. An InputOnly window
            # answers BadMatch, which _ignore_errors drops.
            self.x.XSetWindowBackground(self.dpy, w, 0xFF000000)
            root, parent = Window(), Window()
            children, n = POINTER(Window)(), c_uint()
            if self.x.XQueryTree(self.dpy, w, byref(root), byref(parent),
                                 byref(children), byref(n)) and children:
                todo += [children[i] for i in range(n.value)]
                self.x.XFree(children)

    def set_hidden(self, win, on):
        """Unmap (or map back) i3's frame around the window: nothing of it is
        drawn and it takes no click, while the client and i3's tree stay as
        they are (place, size, layer). i3 maps a frame only when its own idea of
        it changes, so it leaves ours unmapped; an UnmapNotify for a frame it
        just counts and ignores. A window that will come back gets a black
        background first (set_black_background): if it is frozen by then, it
        shows black, not a copy of the screen."""
        frame = self.frame_of(win)
        if frame:
            if on:
                self.set_black_background(win)
            (self.x.XUnmapWindow if on else self.x.XMapWindow)(self.dpy, frame)

    def destroy(self, win):
        self.x.XDestroyWindow(self.dpy, win)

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
