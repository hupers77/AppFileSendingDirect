#!/usr/bin/env python3
"""
sender.py — 1단계: 핵심 전송 (Windows에서 실행)

역할: 지정한 파일을 지정 포트에서 TCP 서버로 대기하다가,
      맥(수신)이 접속하면 메타데이터(파일명/크기) 먼저 보내고
      이어서 파일 바이트를 청크 단위로 스트리밍한다.

1단계 범위:
  - 고정 IP:포트 (검색/mDNS 없음)
  - 단일 파일만 (폴더/다중 파일은 2단계)
  - 해시 검증 없음 (2단계)
  - 암호화/페어링 없음 (4단계)
  - 이어받기 없음 (5단계)

사용법:
  python sender.py <보낼 파일 경로> [--port 52000] [--host 0.0.0.0]

예:
  python sender.py "C:/Users/me/Desktop/test.zip"
"""

import argparse
import socket
import struct
import sys
import time
from pathlib import Path

CHUNK_SIZE = 4 * 1024 * 1024  # 4MB — 메모리 점유를 낮게 유지하면서도 처리량이 좋은 크기


def human(n: float) -> str:
    """바이트 수를 사람이 읽기 좋은 단위로 변환."""
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f}{unit}"
        n /= 1024
    return f"{n:.1f}TB"


def send_file(conn: socket.socket, file_path: Path) -> None:
    file_size = file_path.stat().st_size
    file_name = file_path.name.encode("utf-8")

    # --- 메타데이터 프레임: [이름 길이(4B)][이름][파일 크기(8B)] ---
    header = struct.pack("!I", len(file_name)) + file_name + struct.pack("!Q", file_size)
    conn.sendall(header)

    # --- 파일 바이트 스트림 (청크 단위) ---
    sent = 0
    start = time.time()
    last_report = start
    with file_path.open("rb") as f:
        while True:
            chunk = f.read(CHUNK_SIZE)
            if not chunk:
                break
            conn.sendall(chunk)
            sent += len(chunk)

            now = time.time()
            if now - last_report >= 0.5 or sent == file_size:
                elapsed = max(now - start, 1e-6)
                speed = sent / elapsed
                pct = (sent / file_size * 100) if file_size else 100
                print(
                    f"\r전송 중: {human(sent)}/{human(file_size)} "
                    f"({pct:5.1f}%)  {human(speed)}/s",
                    end="",
                    flush=True,
                )
                last_report = now

    print()
    elapsed = max(time.time() - start, 1e-6)
    print(f"완료: {file_path.name} ({human(file_size)}) — {elapsed:.1f}초, 평균 {human(file_size/elapsed)}/s")


def main() -> None:
    parser = argparse.ArgumentParser(description="로컬망 파일 송신 (1단계 프로토타입)")
    parser.add_argument("file", type=Path, help="보낼 파일 경로")
    parser.add_argument("--host", default="0.0.0.0", help="바인딩할 주소 (기본: 0.0.0.0, 모든 인터페이스)")
    parser.add_argument("--port", type=int, default=52000, help="대기 포트 (기본: 52000)")
    args = parser.parse_args()

    file_path: Path = args.file
    if not file_path.is_file():
        print(f"오류: 파일을 찾을 수 없습니다 — {file_path}", file=sys.stderr)
        sys.exit(1)

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind((args.host, args.port))
        server.listen(1)
        print(f"대기 중... {args.host}:{args.port}  (보낼 파일: {file_path.name}, {human(file_path.stat().st_size)})")
        print("맥에서 다음처럼 접속하세요:")
        print(f"  python receiver.py <이_PC의_IP> --port {args.port} --out <저장할_폴더>")
        print("Windows 방화벽에서 이 포트의 인바운드를 허용해야 접속이 됩니다.\n")

        conn, addr = server.accept()
        print(f"연결됨: {addr[0]}:{addr[1]}")
        with conn:
            try:
                send_file(conn, file_path)
            except (BrokenPipeError, ConnectionResetError) as e:
                print(f"\n연결이 끊겼습니다: {e}", file=sys.stderr)
                sys.exit(1)


if __name__ == "__main__":
    main()
