"""巡检对演奏脚本的补充。以实际选曲、判定、手柄和返回事件控制同一进程。"""

import re
import time
from concurrent.futures import ThreadPoolExecutor, wait

from PIL import Image

from pjd import play_device as dev


class TourGame(dev.Game):
    functional = True

    def __init__(self, target, folder, data, deadline):
        super().__init__(target, folder, data, deadline, keep_process=True)
        self.extra_pause = 0.
        self.data.update(readings={}, exclude=[])

    def attach(self, prior, sleeping):
        """先核原始身份，确认是本轮的进程才可唤醒或发手柄事件。"""
        self.pid, self.started = prior["pid"], prior["started"]
        self.phase = "选曲"
        dev.position(prior["menu"])
        self.selection = self.log = prior["menu"]
        self.reader = f"tail -c +{prior['offset'] + 1} {dev.LOG}"
        self.snapshot()
        self.owned = True
        self.data.update(pid=self.pid, started=self.started, memory_config=prior["memory_config"])
        if sleeping:
            self.wake()
            self.wait("原进程回到选曲页", 10, self.at_menu)
        # 第二轮没有主动熄屏，也必须按段首温度检查。段内换曲只看热停线。
        if sleeping is not None:
            self.cool(first=True)
        if self.state != "menu" or "[play] begin" in self.log:
            raise dev.StopSegment("接续前原会话不在选曲页，本轮作废")
        self.event("接续原会话", pid=self.pid, started=self.started, sleeping=sleeping)

    def at_menu(self):
        self.snapshot()
        return self.state == "menu" and self.target.shell(dev.FOCUS, timeout=4, check=False).strip()

    def park(self):
        self.snapshot()
        if self.state != "menu" or not self.target.shell(dev.FOCUS, timeout=4, check=False).strip():
            raise dev.StopSegment("段末游戏未停在前台选曲页")
        self.asleep = True
        self.target.shell("input keyevent KEYCODE_SLEEP", timeout=5)

        def sleeping():
            self.snapshot()
            power = self.target.shell("dumpsys power | grep mWakefulness=", timeout=4)
            return re.search(r"mWakefulness=(?:Asleep|Dozing)", power)

        self.wait("段末熄屏", 10, sleeping)
        self.event("段末熄屏", pid=self.pid, started=self.started)

    def poll(self):
        log = super().poll()
        if not self.sampling and self.phase == "选曲" and self.now() >= self.next_temperature:
            self.next_temperature = self.now() + 1
            self.cool()
            return self.log
        return log

    def sample(self):
        now = self.now()
        if now >= self.next_sample:
            self.event("取样开始", second=len(self.recorder.rows), stage=self.phase, due=self.next_sample, actual=now)
            super().sample()
            self.check_due()

    def screenshot(self, name):
        if name != "result.png":
            return super().screenshot(name)
        # 整曲回选曲前也不能因读结算图漏采。等原画面到手后才能按键翻页。
        with ThreadPoolExecutor(1) as pool:
            picture = pool.submit(super().screenshot, name)
            while wait([picture], timeout=.1).not_done:
                self.poll()
            picture.result()

    def check_due(self):
        if self.now() - self.next_sample >= 1:
            raise ValueError(f"错过第 {len(self.recorder.rows)} 秒内存样本，不能补采")

    def cool(self, *, first=False, trigger=None):
        if trigger:
            # 包括读出高温的那次命令。不能借候温重置时钟吞掉整秒。
            self.check_due()
        old = len(self.data["cooling"])
        suspended = self.log.count("graphics suspended")
        start = self.now()
        super().cool(first=first, trigger=trigger)
        if old == len(self.data["cooling"]) or not trigger:
            return
        if self.phase in ("加载", "演奏") and "[play] result " not in self.log:
            self.resume_song(old + 1, suspended)
        # 唤醒、核图期间仍受有效时限约束，但不能算作实际演奏的 20 秒。
        self.extra_pause += self.now() - start

    def resume_song(self, number, suspended):
        """从后台返回有时留在暂停菜单。先查画面，确需继续时才按一次确认。"""
        def resumed():
            self.snapshot()
            tail = self.log.rpartition("graphics suspended")[2]
            return (self.log.count("graphics suspended") > suspended and "graphics resumed" in tail
                    and self.target.shell(dev.FOCUS, timeout=4, check=False).strip())

        self.wait("本次图形恢复", 10, resumed)
        if "[play] result " in self.log:
            return
        name = f"resume-{number}.png"
        self.screenshot(name)
        # 首判前会话仍记作选曲。加载画面本身也没有生命条，只认真实的暂停菜单。
        if self.state != "playing" and not pause_menu(self.folder / name):
            return
        if not playing(self.folder / name):
            self.key("A", "退出暂停菜单")
            self.wait("演奏栏恢复", 6, lambda: self.visible(number), interval=.3)
            begin = re.findall(r"([\d.]+)s [^\n]*graphics suspended", self.log)
            end = re.findall(r"([\d.]+)s \[input\] sample [^\n]*buttons=0x0 ", self.log)
            if not begin or not end or float(end[-1]) < float(begin[-1]):
                raise ValueError("缺少本次暂停及恢复按键的日志时刻")
            self.data["exclude"].append([float(begin[-1]), float(end[-1])])

    def visible(self, number):
        self.snapshot()
        if "[play] result " in self.log:
            return True
        name = f"continued-{number}.png"
        self.screenshot(name)
        return playing(self.folder / name)

    def key(self, key, purpose):
        self.poll()
        count = self.send_key(key, .17, 1, purpose)
        mask = {"Plus": "400", "Up": "2000", "A": "1"}[key]

        def released():
            log = self.poll()
            if not self.released(count):
                return False
            tail = log.rpartition("DM_CTL: press ")[2]
            return tail.startswith(f"0x{mask} ") and f"buttons=0x{mask} " in tail

        self.wait(purpose + "按下及抬起", 4, released)

    def inspect(self, song, short, meter):
        self.select(song.pv, song.difficulty)
        self.measure(meter, "确认前")
        self.begin_song()
        start = self.now() - self.extra_pause
        self.play_until(start + 10)
        self.measure(meter, "首判后10秒")
        # 手机编码并回传 PNG 会超过一秒，取图期间主线程继续逐秒采样。
        with ThreadPoolExecutor(1) as pool:
            picture = pool.submit(self.screenshot, "play.png") if short else None
            self.play_until(start + 20)
            self.measure(meter, "首判后20秒")
            if picture:
                picture.result()
        if short:
            self.phase = "退歌"
            self.key("Plus", "打开暂停菜单")
            self.key("Up", "选择退歌")
            self.key("A", "确认退歌")
            self.wait("中途回到选曲", 15, lambda: "[play] return" in self.poll())
            self.wait_menu()
        else:
            self.wait_result(song.seconds - 20)
            self.back()
        self.check_due()
        self.event("停止取样", next_due=self.next_sample, observed=self.now())
        self.sampling = False
        self.phase = "选曲"
        self.measure(meter, "回选曲后")
        tail = self.log.rpartition("[play] return")[2]
        self.data["menu"] = "".join(line for line in tail.splitlines(True)
                                    if "[play] select " in line or "[play] order " in line)
        self.data["offset"] = int(self.target.shell(f"stat -c %s {dev.LOG}", timeout=4))

    def measure(self, meter, label):
        self.data["readings"][label] = meter.read(self, label)

    def play_until(self, when):
        """每次只等到下一份样本或本次读数时刻，不能把采样时钟当作首判时钟。"""
        while self.now() < self.deadline:
            log = self.poll()
            if "[play] result " in log or "[play] return" in log:
                raise ValueError("未演奏满 20 秒就已结算或返回")
            now = self.now()
            if now - self.extra_pause >= when:
                return
            delay = min(when + self.extra_pause, self.next_sample, self.deadline) - now
            if delay > 0:
                time.sleep(delay)
        raise TimeoutError("等待首判后纹理读数超时")


def pause_menu(path):
    """检查居中 16:9 画面上青色返回项及其下方四条白色选项。"""
    with Image.open(path) as image:
        w, h = image.size
        width, height = min(w, h * 16 / 9), min(h, w * 9 / 16)
        rgb = image.convert("RGB")
        for i in range(5):
            y = round((h - height) / 2 + height * (.228 + i * .135))
            for side in (-1, 1):
                r, g, b = rgb.getpixel((round(w / 2 + side * width * .15), y))
                if i == 0:  # 青色高亮有明暗动画，按色差识别。
                    if min(g, b) - r < 55 or abs(g - b) > 35:
                        return False
                elif min(r, g, b) < 195:
                    return False
        return True


def playing(path):
    """按居中 16:9 游戏区域的相对位置查生命条，兼容外屏黑边和不同截图尺寸。"""
    with Image.open(path) as image:
        w, h = image.size
        width, height = min(w, h * 16 / 9), min(h, w * 9 / 16)
        x, y = (w - width) / 2, (h - height) / 2
        # LIFE 字样会随背景变色，取 SAFETY 右侧的实心生命条。
        box = (x + width * .276, y + height * .057, x + width * .354, y + height * .072)
        region = image.crop(box).convert("RGB")
        green = sum(g > 180 and r < 170 and b < 110 for r, g, b in region.get_flattened_data())
        return green > region.width * region.height * .26
