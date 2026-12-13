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

def save_data(data: int, iso_date: str, iso_time: str, column: int) -> str:
    """Column >= 0. Clears old log files if storage is low."""
    if column < 0:
        return ""

    while storage("/").get_free() <= 1024 * 1024/4:  # Less than 0,25MB
        dirs: list[str] = os.listdir()
        earlyest_log = None
        for dir in dirs:
            if not dir.endswith(".csv"):
                continue
            try:
                filename = dir[:-4] 
            except ValueError:
                continue
            if earlyest_log is None or filename < earlyest_log:
                earlyest_log = filename
            if earlyest_log is not None:
                os.remove(f"{earlyest_log}.csv")
        
    filename = f"{iso_date}.csv"
    commas = "," * (column - 1)

    if filename not in os.listdir():
            with open(filename, "w") as f:
                
                f.write(f"{iso_time},{commas}{data}\n")
    
    timestamp_exists: bool
    with open(filename, "r") as f:
        content: str = f.read()
        timestamps: list[str] = []
        for line in content.splitlines():
            if line:
                timestamps.append(line.split(",")[0])
        if any(timestamp == iso_date for timestamp in timestamps):
            timestamp_exists = True
            # Update the existing row with the new data
            rows = content.splitlines()
            i = 0
            for row in rows:
                if row.startswith(iso_date):
                    columns = row.split(",")
                    columns[column + 1] = str(data)
                    updated_row = ",".join(columns)
                    rows[i] = updated_row
                    return filename
                i += 1
        else:
            with open(filename, "a") as f:
                        f.write(f"{iso_time},{commas}{data}\n")
                        return filename
    return ""

async def main():
    global AP_IP
    AP_IP = access_point_setup(ssid="PicoW-Control")
    asyncio.create_task(dns_server())
    await asyncio.start_server(handle_http_client, "0.0.0.0", 80)
    while True:
        await asyncio.sleep(1)

if __name__ == "__main__":
    asyncio.run(main())