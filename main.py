# This is written in micropython

import os
import uasyncio as asyncio
import network
from machine import RTC, ADC, Pin
import socket
from ujson import loads
import random
import time

led: Pin = Pin("LED", Pin.OUT)
rtc: RTC = RTC()
AP_IP: str = ""
LOG_DIR: str = "/logs"

def ensure_log_dir():
    try:
        os.stat(LOG_DIR)
    except OSError:
        os.mkdir(LOG_DIR)

class storage:
    """Class to read storage space. Takes a path as an argument."""

    def __init__(self, path: str):
        stat = os.statvfs(path)

        block_size = stat[0]
        total_blocks = stat[2]
        free_blocks = stat[3]

        self.total_space = block_size * total_blocks
        self.free_space = block_size * free_blocks
        self.used_space = self.total_space - self.free_space

    def get_free(self):
        """Return the free space in bytes."""
        return self.free_space

    def get_used(self):
        """Return the used space in bytes."""
        return self.used_space

    def get_total(self):
        """Return the total space in bytes."""
        return self.total_space

class iso_date_time:
    """Class to convert iso date-time strings to a tuple of integers."""

    def __init__(self, iso_date_time_str: str):
        self.iso_date_time_str = iso_date_time_str
        self.year = int(iso_date_time_str[0:4])
        self.month = int(iso_date_time_str[5:7])
        self.day = int(iso_date_time_str[8:10])
        self.hour = int(iso_date_time_str[11:13])
        self.minute = int(iso_date_time_str[14:16])
        self.second = int(iso_date_time_str[17:19])
        self.offset = int(iso_date_time_str[19:22])

    def get_date(self) -> str:
        """Return the date in the format YYYY-MM-DD."""
        return f"{self.year:04d}-{self.month:02d}-{self.day:02d}"

    def get_time(self) -> str:
        """Return the time in the format HH:MM:SS."""
        return f"{self.hour:02d}:{self.minute:02d}:{self.second:02d}"

    def get_offset(self) -> str:
        """Return the offset in the format +HH:MM."""
        return f"{self.offset:+03d}:00"

    def is_younger_than(self, iso_date_time_str: str) -> bool:
        """Return True if self is younger than other."""
        other = iso_date_time(iso_date_time_str)
        return (self.year, self.month, self.day, self.hour, self.minute, self.second) > (other.year, other.month, other.day, other.hour, other.minute, other.second)

    def is_older_than_or_equal_to(self, iso_date_time_str: str) -> bool:
        """Return True if self is older than or equal to other."""
        other = iso_date_time(iso_date_time_str)
        return (self.year, self.month, self.day, self.hour, self.minute, self.second) <= (other.year, other.month, other.day, other.hour, other.minute, other.second)

    def increment_day(self):
        """Increment the date by one day."""
        self.day += 1
        month_lengths = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
        days_in_month = month_lengths[self.month - 1]
        if self.month == 2 and (self.year % 400 == 0 or (self.year % 4 == 0 and self.year % 100 != 0)):
            days_in_month = 29

        if self.day > days_in_month:
            self.day = 1
            self.month += 1
            if self.month > 12:
                self.month = 1
                self.year += 1

    def increment_hour(self):
        """Increment the date and time by one hour."""
        self.hour += 1
        if self.hour > 23:
            self.hour = 0
            self.increment_day()

    def itarate_over_days(self, other_iso_date_time_str: str):
        """Yield iso date-time strings for each day between self and other."""
        current = iso_date_time(self.get_date() + "T00:00:00" + self.get_offset())
        while current.is_older_than_or_equal_to(other_iso_date_time_str):
            yield f"{current.year:04d}-{current.month:02d}-{current.day:02d}"
            current.increment_day()

    def itareate_over_hours(self, other_iso_date_time_str: str):
        """Yield iso date-time strings for each hour between self and other."""
        current = iso_date_time(f"{self.get_date()}T{self.hour:02d}:00:00{self.get_offset()}")
        while current.is_older_than_or_equal_to(other_iso_date_time_str):
            yield f"{current.year:04d}-{current.month:02d}-{current.day:02d}T{current.hour:02d}:00:00+00:00"
            current.increment_hour()
class read_logs:
    """Class to read logs. Takes a start and end iso date-time as arguments."""

    def __init__(self, start_date_time: str, end_date_time: str):
        self.start_date_time = start_date_time
        self.end_date_time = end_date_time
        self.logs: dict[str, list[str]] = {}
        ensure_log_dir()

        for day in iso_date_time(self.start_date_time).itarate_over_days(self.end_date_time):
            filename = f"{day}.csv"
            if filename in os.listdir(LOG_DIR):
                with open(f"{LOG_DIR}/{filename}", "r") as f:
                    for line in f:
                        time_str, *data = line.strip().split(",")
                        iso_date_time_str = f"{day}T{time_str}+00:00"
                        if iso_date_time_str >= self.start_date_time and iso_date_time_str <= self.end_date_time:
                            self.logs[iso_date_time_str] = data
        if self.logs == {}:
            raise ValueError("No logs found in the specified period.")

    def get_logs(self) -> dict[str, list[str]]:
        """Return the logs as a dictionary with iso date-time strings as keys and lists of data as values."""
        return self.logs

    def get_mean(self, column: int) -> float:
        """Return the mean/average of the specified column in the logs. Column index starts at 0. Returns 0.0 if no valid data is found."""
        if column < 0:
            return 0.0
        column += 1  # Adjust for the time column
        total = 0
        count = 0
        for data in self.logs.values():
            if len(data) >= column and data[column] != "":
                total += float(data[column])
                count += 1
        return total / count if count > 0 else 0.0

    def get_median(self, column: int) -> float:
        """Return the median of the specified column in the logs. Column index starts at 0. Returns 0.0 if no valid data is found."""
        if column < 0:
            return 0.0
        column += 1  # Adjust for the time column
        values = []
        for data in self.logs.values():
            if len(data) >= column and data[column] != "":
                values.append(float(data[column ]))
        values.sort()
        n = len(values)
        if n == 0:
            return 0.0
        elif n % 2 == 1:
            return values[n // 2]
        else:
            return (values[n // 2 - 1] + values[n // 2]) / 2

    def get_max(self, column: int) -> float:
        """Return the maximum of the specified column in the logs. Column index starts at 0. Returns 0.0 if no valid data is found."""
        if column < 0:
            return 0.0
        column += 1  # Adjust for the time column
        
        max_value = None
        for data in self.logs.values():
            if len(data) >= column and data[column] != "":
                value = float(data[column])
                if max_value is None or value > max_value:
                    max_value = value
        return max_value if max_value is not None else 0.0

    def get_min(self, column: int) -> float:
        """Return the minimum of the specified column in the logs. Column index starts at 0. Returns 0.0 if no valid data is found."""
        if column < 0:
            return 0.0
        column += 1  # Adjust for the time column
        
        min_value = None
        for data in self.logs.values():
            if len(data) >= column and data[column] != "":
                value = float(data[column])
                if min_value is None or value < min_value:
                    min_value = value
        return min_value if min_value is not None else 0.0


def access_point_setup(ssid="PicoW"):
    ap = network.WLAN(network.AP_IF)
    ap.config(essid=ssid, security=0)
    ap.active(True)
    while not ap.active():
        pass
    return ap.ifconfig()[0]

# 2026-12-11T13:31:00+01:00
def get_now():
    """Returns the current date and time in the format ("YYYY-MM-DD", "HH:MM:SS+offset")"""
    y, m, d, _, hh, mm, ss, _ = rtc.datetime()
    offset = 0
    if ".env.json" in os.listdir():
        with open(".env.json", "r") as f:
            env = loads(f.read())
            offset = env.get("offset", 0)
    return f"{y:04d}-{m:02d}-{d:02d}", f"{hh:02d}:{mm:02d}:{ss:02d}+{offset}"

async def dns_server():
    udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp_sock.setblocking(False)
    udp_sock.bind(("0.0.0.0", 53))
    ip_bytes = bytes(map(int, AP_IP.split(".")))
    while True:
        try:
            data, addr = udp_sock.recvfrom(512)
            resp = data[:2] + b"\x81\x80" + data[4:6]*2 + b"\x00\x00\x00\x00" + data[12:]
            resp += b"\xc0\x0c\x00\x01\x00\x01\x00\x00\x00\x3c\x00\x04" + ip_bytes
            udp_sock.sendto(resp, addr)
        except OSError:
            await asyncio.sleep_ms(10)

def parse_params(request_line):
    params = {}
    if "?" in request_line:
        query = request_line.split("?")[1].split(" ")[0]
        for pair in query.split("&"):
            if "=" in pair:
                k, v = pair.split("=", 1)
                params[k] = v.replace("%3A", ":")
    return params

def web_page(led_state, q_date, q_start, q_end, rows_html):
    status = "ON" if led_state else "OFF"
    return f"""<!DOCTYPE html>
<html>
<head>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <style>
        body {{ font-family: Arial, sans-serif; text-align: center; margin: 16px; }}
        .box {{ border: 1px solid #ddd; padding: 12px; border-radius: 8px; max-width: 420px; margin: 12px auto; }}
        .btn {{ display: inline-block; padding: 10px 18px; color: white; text-decoration: none; border-radius: 5px; border: none; font-size: 15px; cursor: pointer; }}
        .on {{ background: #4CAF50; }} .off {{ background: #f44336; }} .qry {{ background: #2196F3; }}
        input {{ padding: 6px; margin: 4px; font-size: 14px; }}
        table {{ width: 100%; border-collapse: collapse; margin-top: 10px; }}
        th, td {{ border: 1px solid #ddd; padding: 6px; }}
        th {{ background: #f4f4f4; }}
    </style>
    <script>

    </script>
</head>
<body>
    <div class="box">
        <h3>LED Control ({status})</h3>
        <a href="/?led=on" class="btn on">Turn ON</a>
        <a href="/?led=off" class="btn off">Turn OFF</a>
    </div>

    <div class="box">
        <h3>Lookup Time Period</h3>
        <form method="GET" action="/">
            Date: <input type="date" name="date" value="{q_date}"><br>
            From: <input type="time" name="start" value="{q_start}">
            To: <input type="time" name="end" value="{q_end}"><br>
            <button type="submit" class="btn qry">Search Logs</button>
        </form>
        <table>
            <tr><th>Time</th><th>Temperature</th></tr>
            {rows_html}
        </table>
    </div>
</body>
</html>"""

async def handle_http_client(reader, writer):
    try:
        request_line = await reader.readline()
        if not request_line:
            await writer.aclose()
            return
        req = request_line.decode("utf-8")
        while True:
            header = await reader.readline()
            if not header or header == b"\r\n":
                break

        params = parse_params(req)

        # Handle silent browser clock sync
        if "/sync" in req and "ts" in params:
            t = [int(x) for x in params["ts"].split(",")]
            rtc.datetime((t[0], t[1], t[2], t[3], t[4], t[5], t[6], 0))
            writer.write("HTTP/1.1 204 No Content\r\nConnection: close\r\n\r\n")
            await writer.drain()
            return

        if params.get("led") == "on":
            led.value(1)
        elif params.get("led") == "off":
            led.value(0)

        today_str, _ = get_now()
        q_date = params.get("date", today_str)
        q_start = params.get("start", "00:00")
        q_end = params.get("end", "23:59")

        # rows_html = query_period(q_date, q_start, q_end)
        rows_html = ""
        html = web_page(led.value(), q_date, q_start, q_end, rows_html)

        writer.write("HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nConnection: close\r\n\r\n")
        writer.write(html)
        await writer.drain()
    except Exception as e:
        print("HTTP error:", e)
    finally:
        await writer.aclose()

def genarate_fake_data() -> int:
    return random.randrange(5, 120)

def save_data(data: int, iso_date: str, iso_time: str, column: int) -> str:
    """Column >= 0. Clears old log files if storage is low."""
    if column < 0:
        return ""

    ensure_log_dir()
    while storage("/").get_free() <= 1024 * 1024 / 4:
        oldest_log = None
        for entry in os.listdir(LOG_DIR):
            if entry.endswith(".csv") and (oldest_log is None or entry < oldest_log):
                oldest_log = entry
        if oldest_log is None:
            break
        os.remove(f"{LOG_DIR}/{oldest_log}")
        
    filename = f"{iso_date}.csv"
    filepath = f"{LOG_DIR}/{filename}"
    commas = "," * column

    if filename not in os.listdir(LOG_DIR):
            with open(filepath, "w") as f:
                
                f.write(f"{iso_time},{commas}{data}\n")
    
    with open(filepath, "r") as f:
        content: str = f.read()
    rows = content.splitlines()
    for i, row in enumerate(rows):
        if row and row.split(",", 1)[0] == iso_time:
            columns = row.split(",")
            while len(columns) <= column + 1:
                columns.append("")
            columns[column + 1] = str(data)
            rows[i] = ",".join(columns)
            with open(filepath, "w") as f:
                f.write("\n".join(rows) + "\n")
            return filename

    with open(filepath, "a") as f:
        f.write(f"{iso_time},{commas}{data}\n")
    return filename

async def main():
    global AP_IP
    AP_IP = access_point_setup(ssid="PicoW-Control")
    asyncio.create_task(dns_server())
    await asyncio.start_server(handle_http_client, "0.0.0.0", 80)
    while True:
        await asyncio.sleep(1)

if __name__ == "__main__":
    asyncio.run(main())