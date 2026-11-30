import ctypes
import sys
from ctypes import wintypes

from .xshape import XWindowShape

WINDOWS = sys.platform == "win32"
CLEAR_COLOR = "#ff00ff"

GWL_STYLE = -16
WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_NOOWNERZORDER = 0x0200


def enable_dpi_awareness():
    if not WINDOWS:
        return
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    try:
        # Tk 8.6 renders natively at the session DPI when set before creating a window.
        set_awareness = user32.SetProcessDpiAwarenessContext
        set_awareness.argtypes = [ctypes.c_void_p]
        set_awareness.restype = wintypes.BOOL
        if set_awareness(ctypes.c_void_p(-2)):
            return
    except AttributeError:
        pass
    user32.SetProcessDPIAware()


class WindowChrome:
    def __init__(self, root):
        self.root = root
        self.visible = True
        self.transparent = False
        self.drag = None
        self.resize_start = None
        self.shape = None
        if root.tk.call("tk", "windowingsystem") == "x11":
            try:
                self.shape = XWindowShape(root.winfo_screen())
            except OSError:
                pass  # An X server without Shape can still use whole-window opacity.
        if WINDOWS:
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            user32.GetParent.argtypes = [wintypes.HWND]
            user32.GetParent.restype = wintypes.HWND
            user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
            user32.GetWindowLongW.restype = ctypes.c_long
            user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
            user32.SetWindowPos.argtypes = [
                wintypes.HWND,
                wintypes.HWND,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                wintypes.UINT,
            ]
            user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
            user32.GetWindowRect.restype = wintypes.BOOL
            self.user32 = user32

    def handle(self):
        client = self.root.winfo_id()
        return self.user32.GetParent(client) or client

    def apply(self, visible):
        if WINDOWS:
            if not self.root.winfo_ismapped():
                self.visible = visible
                return
            hwnd = self.handle()
            style = self.user32.GetWindowLongW(hwnd, GWL_STYLE)
            frame = WS_CAPTION | WS_THICKFRAME
            desired = style | frame if visible else style & ~frame
            if desired != style:
                self.user32.SetWindowLongW(hwnd, GWL_STYLE, desired)
                # Recompute the non-client area while preserving position, size, and Z order.
                flags = SWP_NOSIZE | SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED | SWP_NOOWNERZORDER
                self.user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, flags)
        elif visible != self.visible:
            if visible and self.shape and self.root.winfo_ismapped():
                self.shape.apply(self.frame_id(), None)
            self.visible = visible
            mapped = self.root.winfo_ismapped()
            if mapped:
                self.root.withdraw()
            self.root.overrideredirect(not visible)
            if mapped:
                self.root.deiconify()
        self.visible = visible

    @property
    def background_key(self):
        return CLEAR_COLOR if WINDOWS and self.transparent else ""

    @property
    def uses_shape(self):
        return self.shape is not None and self.transparent and not self.visible

    def apply_transparency(self, enabled, opacity):
        self.transparent = enabled
        self.root.attributes("-alpha", opacity if enabled else 1.0)
        if WINDOWS:
            self.root.attributes("-transparentcolor", self.background_key)
        elif not enabled and not self.visible and self.shape and self.root.winfo_ismapped():
            self.shape.apply(self.frame_id(), None)

    def frame_id(self):
        return int(str(self.root.wm_frame()), 0)

    def shape_panels(self, rectangles):
        if self.uses_shape and self.root.winfo_ismapped():
            self.shape.apply(self.frame_id(), rectangles)

    def close(self):
        if self.shape:
            self.shape.close()

    def _native_bounds(self):
        bounds = wintypes.RECT()
        return bounds if self.user32.GetWindowRect(self.handle(), ctypes.byref(bounds)) else None

    def start_drag(self, event):
        bounds = self._native_bounds() if WINDOWS else None
        x, y = (bounds.left, bounds.top) if bounds else (self.root.winfo_x(), self.root.winfo_y())
        self.drag = (event.x_root - x, event.y_root - y)

    def move(self, event):
        if self.drag is None:
            return
        x = event.x_root - self.drag[0]
        y = event.y_root - self.drag[1]
        if WINDOWS:
            self.user32.SetWindowPos(self.handle(), None, x, y, 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE)
        else:
            self.root.geometry(f"{x:+d}{y:+d}")

    def start_resize(self, event):
        bounds = self._native_bounds() if WINDOWS else None
        width, height = self.root.winfo_width(), self.root.winfo_height()
        if bounds:
            width, height = bounds.right - bounds.left, bounds.bottom - bounds.top
        self.resize_start = (event.x_root, event.y_root, width, height)

    def resize(self, event):
        if self.resize_start is None:
            return
        x, y, width, height = self.resize_start
        min_width, min_height = self.root.minsize()
        width = max(min_width, width + event.x_root - x)
        height = max(min_height, height + event.y_root - y)
        if WINDOWS:
            self.user32.SetWindowPos(
                self.handle(), None, 0, 0, width, height, SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE
            )
        else:
            self.root.geometry(f"{width}x{height}")
