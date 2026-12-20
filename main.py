# This is written in micropython

import os
import uasyncio as asyncio
import network
from machine import RTC, ADC, Pin
import socket
from ujson import dumps, loads
import random
import time

led: Pin = Pin("LED", Pin.OUT)
rtc: RTC = RTC()
AP_IP: str = ""
LOG_DIR: str = "/logs"
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
}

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
        try:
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
        except MemoryError:
            self.logs.clear()
            raise
        if self.logs == {}:
            raise ValueError("No logs found in the specified period.")

    def get_logs(self) -> dict[str, list[str]]:
        """Return the logs as a dictionary with iso date-time strings as keys and lists of data as values."""
        return self.logs

    def get_mean(self, column: int) -> float:
        """Return the mean/average of the specified column in the logs. Column index starts at 0. Returns 0.0 if no valid data is found."""
        if column < 0:
            return 0.0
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
                params[k] = url_decode(v)
    return params

def url_decode(value):
    """Decode query values without depending on CPython-only URL modules."""
    value = value.replace("+", " ")
    decoded = ""
    index = 0
    while index < len(value):
        if value[index] == "%" and index + 2 < len(value):
            try:
                decoded += chr(int(value[index + 1:index + 3], 16))
                index += 3
                continue
            except ValueError:
                pass
        decoded += value[index]
        index += 1
    return decoded

def valid_date(value):
    if (len(value) != 10 or value[4] != "-" or value[7] != "-"
            or not value[:4].isdigit() or not value[5:7].isdigit()
            or not value[8:].isdigit()):
        return False
    year = int(value[:4])
    month = int(value[5:7])
    day = int(value[8:])
    if month < 1 or month > 12:
        return False
    month_lengths = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
    days_in_month = month_lengths[month - 1]
    if month == 2 and (year % 400 == 0 or (year % 4 == 0 and year % 100 != 0)):
        days_in_month = 29
    return 1 <= day <= days_in_month

def valid_time(value):
    if len(value) not in (5, 8) or value[2] != ":":
        return False
    if len(value) == 8 and value[5] != ":":
        return False
    try:
        hour = int(value[:2])
        minute = int(value[3:5])
        second = int(value[6:8]) if len(value) == 8 else 0
        return hour < 24 and minute < 60 and second < 60
    except ValueError:
        return False

def logs_for_period(date, start, end):
    """Return log entries with timestamps inside the requested local day period."""
    if not valid_date(date) or not valid_time(start) or not valid_time(end):
        raise ValueError("Invalid date or time")
    if len(start) == 5:
        start += ":00"
    if len(end) == 5:
        end += ":59"
    start_datetime = date + "T" + start + "+00:00"
    end_datetime = date + "T" + end + "+00:00"
    if start_datetime > end_datetime:
        raise ValueError("Start time must not be after end time")

    logs = read_logs(start_datetime, end_datetime).get_logs()
    entries = []
    for timestamp in sorted(logs):
        entries.append({"timestamp": timestamp, "values": logs[timestamp]})
    return entries

async def send_response(writer, status, content_type, body=b""):
    if isinstance(body, str):
        body = body.encode()
    reason = {200: "OK", 204: "No Content", 400: "Bad Request",
              404: "Not Found", 500: "Internal Server Error"}.get(status, "Error")
    headers = ("HTTP/1.1 %d %s\r\n" % (status, reason))
    if content_type:
        headers += "Content-Type: %s\r\n" % content_type
    headers += "Content-Length: %d\r\nConnection: close\r\n\r\n" % len(body)
    writer.write(headers.encode() + body)
    await writer.drain()

async def send_json(writer, status, payload):
    await send_response(writer, status, "application/json; charset=utf-8", dumps(payload))

async def serve_static_file(writer, path):
    file_info = STATIC_FILES.get(path)
    if file_info is None:
        await send_response(writer, 404, "text/plain; charset=utf-8", b"Not found")
        return
    filename, content_type = file_info
    try:
        with open(filename, "rb") as f:
            body = f.read()
    except OSError:
        await send_response(writer, 404, "text/plain; charset=utf-8", b"Not found")
        return
    await send_response(writer, 200, content_type, body)

async def handle_http_client(reader, writer):
    try:
        request_line = await reader.readline()
        if not request_line:
            return
        req = request_line.decode("utf-8")
        while True:
            header = await reader.readline()
            if not header or header == b"\r\n":
                break

        params = parse_params(req)
        request = req.split()
        method = request[0] if request else "GET"
        path = request[1].split("?", 1)[0] if len(request) > 1 else "/"
        if method != "GET":
            await send_json(writer, 400, {"error": "Only GET is supported"})
            return

        # Handle silent browser clock sync
        if path in ("/sync", "/api/sync") and "ts" in params:
            try:
                t = [int(x) for x in params["ts"].split(",")]
                if len(t) != 7:
                    raise ValueError("Expected seven timestamp fields")
                rtc.datetime((t[0], t[1], t[2], t[3], t[4], t[5], t[6], 0))
            except (ValueError, IndexError):
                await send_json(writer, 400, {"error": "Invalid timestamp"})
                return
            await send_response(writer, 204, None)
            return

        led_command = (params.get("state") if path == "/api/led"
                       else params.get("led") if path == "/" else None)
        if led_command == "on":
            led.value(1)
        elif led_command == "off":
            led.value(0)

        if path == "/api/status":
            today, _ = get_now()
            await send_json(writer, 200, {
                "led": "on" if led.value() else "off",
                "date": today,
            })
        elif path == "/api/led":
            if led_command not in ("on", "off"):
                await send_json(writer, 400, {"error": "state must be on or off"})
            else:
                await send_json(writer, 200, {"led": led_command})
        elif path == "/api/logs":
            today, _ = get_now()
            date = params.get("date", today)
            start = params.get("start", "00:00")
            end = params.get("end", "23:59")
            try:
                entries = logs_for_period(date, start, end)
            except ValueError as error:
                if str(error) == "No logs found in the specified period.":
                    await send_json(writer, 200, {
                        "date": date, "start": start, "end": end, "logs": [],
                    })
                else:
                    await send_json(writer, 400, {"error": str(error)})
            except OSError as error:
                await send_json(writer, 500, {"error": str(error)})
            else:
                await send_json(writer, 200, {
                    "date": date, "start": start, "end": end, "logs": entries,
                })
        elif path in STATIC_FILES:
            await serve_static_file(writer, path)
        elif not path.startswith("/api/"):
            await serve_static_file(writer, "/")
        else:
            await send_json(writer, 404, {"error": "Not found"})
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