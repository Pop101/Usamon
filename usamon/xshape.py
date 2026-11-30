import ctypes

SHAPE_BOUNDING = 0
SHAPE_SET = 0
UNSORTED = 0


class XRectangle(ctypes.Structure):
    _fields_ = [
        ("x", ctypes.c_short),
        ("y", ctypes.c_short),
        ("width", ctypes.c_ushort),
        ("height", ctypes.c_ushort),
    ]


class XWindowShape:
    """Clip the floating window to its visible panels on Linux/X11."""

    def __init__(self, display_name):
        x11 = ctypes.CDLL("libX11.so.6")
        extension = ctypes.CDLL("libXext.so.6")
        display_pointer, window_id, integer = ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int
        x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        x11.XOpenDisplay.restype = display_pointer
        x11.XCloseDisplay.argtypes = [display_pointer]
        x11.XFlush.argtypes = [display_pointer]
        extension.XShapeQueryExtension.argtypes = [
            display_pointer,
            ctypes.POINTER(integer),
            ctypes.POINTER(integer),
        ]
        extension.XShapeQueryExtension.restype = integer
        extension.XShapeCombineRectangles.argtypes = [
            display_pointer,
            window_id,
            integer,
            integer,
            integer,
            ctypes.POINTER(XRectangle),
            integer,
            integer,
            integer,
        ]
        extension.XShapeCombineRectangles.restype = None
        extension.XShapeCombineMask.argtypes = [
            display_pointer,
            window_id,
            integer,
            integer,
            integer,
            window_id,
            integer,
        ]
        extension.XShapeCombineMask.restype = None
        display = x11.XOpenDisplay(display_name.encode())
        if not display:
            raise OSError("Could not open the X display.")
        event_base, error_base = integer(), integer()
        if not extension.XShapeQueryExtension(display, ctypes.byref(event_base), ctypes.byref(error_base)):
            x11.XCloseDisplay(display)
            raise OSError("X11 Shape is unavailable.")
        self.x11, self.extension, self.display = x11, extension, display
        self.last_shape = None

    def apply(self, window, bounds):
        if self.last_shape == (window, bounds):
            return
        if bounds:
            rectangles = (XRectangle * len(bounds))(*(XRectangle(*panel) for panel in bounds))
            self.extension.XShapeCombineRectangles(
                self.display,
                window,
                SHAPE_BOUNDING,
                0,
                0,
                rectangles,
                len(rectangles),
                SHAPE_SET,
                UNSORTED,
            )
        else:
            self.extension.XShapeCombineMask(self.display, window, SHAPE_BOUNDING, 0, 0, 0, SHAPE_SET)
        self.x11.XFlush(self.display)
        self.last_shape = (window, bounds)

    def close(self):
        self.x11.XCloseDisplay(self.display)
