import subprocess
import sys

hex_data = subprocess.check_output([
    r"C:\Program Files\Wireshark\tshark.exe",
    "-r", "E:\\a.pcapng",
    "-Y", "tcp.port == 62263 and frame.number >= 1334 and frame.number <= 1365",
    "-T", "fields",
    "-e", "frame.number",
    "-e", "frame.len",
    "-e", "tls.app_data"
], encoding="utf-8", errors="replace")

for line in hex_data.strip().split('\n'):
    if not line.strip():
        continue
    parts = line.split('\t')
    if len(parts) < 3:
        continue
    frame_num = parts[0]
    frame_len = parts[1]
    hex_str = parts[2].replace(':', '')
    try:
        data = bytes.fromhex(hex_str)
        text = data.decode('utf-8', errors='replace')
        print(f"=== Frame {frame_num} (len={frame_len}) ===")
        print(text[:500])
        print()
    except Exception as e:
        print(f"Frame {frame_num}: decode error: {e}")
        try:
            data = bytes.fromhex(hex_str)
            print(f"  Raw bytes: {data[:100]}")
        except:
            pass
        print()
