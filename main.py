import network
import socket
import asyncio
from machine import Pin

# 1. Setup Onboard LED and Open Access Point
led = Pin("LED", Pin.OUT)
ssid = "PicoW-Control"

ap = network.WLAN(network.AP_IF)
ap.config(essid=ssid, security=0)
ap.active(True)

while not ap.active():
    pass

AP_IP = ap.ifconfig()[0]  # Typically 192.168.4.1
print(f"Captive Portal active on '{ssid}' at http://{AP_IP}")

# 2. HTML Webpage
def web_page(led_state):
    status = "ON" if led_state else "OFF"
    color = "#4CAF50" if led_state else "#f44336"
    return f"""<!DOCTYPE html>
<html>
<head>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <style>
        body {{ font-family: Arial, sans-serif; text-align: center; margin-top: 50px; }}
        .btn {{ display: inline-block; padding: 15px 30px; font-size: 20px; color: white; 
                text-decoration: none; border-radius: 8px; margin: 10px; }}
        .on {{ background-color: #4CAF50; }}
        .off {{ background-color: #f44336; }}
    </style>
</head>
<body>
    <h1>Pico W LED Control</h1>
    <p>Current State: <strong style="color:{color};">{status}</strong></p>
    <a href="/?led=on" class="btn on">Turn ON</a>
    <a href="/?led=off" class="btn off">Turn OFF</a>
</body>
</html>"""

# 3. Catch-All DNS Server (Redirects all domains to AP_IP)
async def run_dns_server():
    udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp_sock.setblocking(False)
    udp_sock.bind(("0.0.0.0", 53))
    ip_bytes = bytes(map(int, AP_IP.split(".")))

    while True:
        try:
            data, addr = udp_sock.recvfrom(512)
            # Construct a minimal DNS response pointing to AP_IP
            transaction_id = data[:2]
            flags = b"\x81\x80"
            counts = data[4:6] + data[4:6] + b"\x00\x00\x00\x00"
            query = data[12:]
            answer = b"\xc0\x0c\x00\x01\x00\x01\x00\x00\x00\x3c\x00\x04" + ip_bytes
            udp_sock.sendto(transaction_id + flags + counts + query + answer, addr)
        except OSError:
            await asyncio.sleep_ms(10)

# 4. Async HTTP Web Server
async def handle_http_client(reader, writer):
    try:
        request_line = await reader.readline()
        if not request_line:
            await writer.aclose()
            return

        request = request_line.decode("utf-8")
        # Read remaining HTTP headers
        while True:
            header = await reader.readline()
            if not header or header == b"\r\n":
                break

        # Toggle LED based on URL query
        if "/?led=on" in request:
            led.value(1)
        elif "/?led=off" in request:
            led.value(0)

        # Serve the control page for ANY requested path (including OS captive checks)
        response = web_page(led.value())
        writer.write("HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nConnection: close\r\n\r\n")
        writer.write(response)
        await writer.drain()
    except Exception as e:
        print("HTTP error:", e)
    finally:
        await writer.aclose()

# 5. Start Both Servers Together
async def main():
    asyncio.create_task(run_dns_server())
    await asyncio.start_server(handle_http_client, "0.0.0.0", 80)
    while True:
        await asyncio.sleep(1)

asyncio.run(main())