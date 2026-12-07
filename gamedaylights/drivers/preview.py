"""A virtual LED string drawn in the web page: try everything without hardware (and record demo GIFs)."""
from .base import PixelDriver


class Preview(PixelDriver):
    type = "preview"

    def start(self):
        self.set_layout(int(self.cfg.get("leds", 100)))
        self.last = "000000" * self.n
        self.ok, self.error = True, None

    def take_over(self):
        self.active = True

    def release(self):
        self.active = False
        self.last = "000000" * self.n

    def keepalive(self):
        pass

    def send(self, colors):
        out = []
        for r, g, b, w in colors:
            out.append("%02x%02x%02x" % (min(255, r + w), min(255, g + w), min(255, b + w)))
        self.last = "".join(out)
