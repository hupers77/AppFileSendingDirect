#!/usr/bin/env python3
"""
receiver.py — 1단계: 핵심 전송 (맥에서 실행)

역할: 윈도우(송신)의 IP:포트로 접속해서 메타데이터(파일명/크기)를
      먼저 받고, 이어서 파일 바이트를 청크 단위로 받아 디스크에 기록한다.

1단계 범위:
  - 고정 IP:포트 (검색/mDNS 없음, 수동으로 IP 입력)
  - 단일 파일만
  - 해시 검증 없음, 이어받기 없음, 암호화 없음 (다음 단계에서 추가)

사용법:
  python receiver.py <윈도우_PC의_IP> [--port 52000] [--out ./received]

예:
  python receiver.py 192.168.50.1 --port 52000 --out ~/Downloads
"""

import argparse
import socket
import struct
import sys
import time
from pathlib import Path

CHUNK_SIZE = 4 * 1024 * 1024  # 송신 측과 맞출 필요는 없지만 동일하게 사용
RECV_BUF = 1024 * 1024  # 한 번의 recv() 호출로 읽는 최대 바이트


def human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f}{unit}"
        n /= 1024
    return f"{n:.1f}TB"


def recv_exact(sock: socket.socket, n: int) -> bytes:
    """정확히 n바이트를 받을 때까지 반복 수신. TCP는 경계가 없으므로 필수."""
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("상대가 연결을 종료했습니다 (예상보다 적게 받음)")
        buf.extend(chunk)
    return bytes(buf)


def receive_file(sock: socket.socket, out_dir: Path) -> Path:
    # --- 메타데이터 프레임 읽기: [이름 길이(4B)][이름][파일 크기(8B)] ---
    name_len = struct.unpack("!I", recv_exact(sock, 4))[0]
    file_name = recv_exact(sock, name_len).decode("utf-8")
    file_size = struct.unpack("!Q", recv_exact(sock, 8))[0]

    out_dir.mkdir(parents=True, exist_ok=True)
    dest = out_dir / file_name

    # 동일 파일명이 이미 있으면 덮어쓰지 않고 번호를 붙인다
    if dest.exists():
        stem, suffix = dest.stem, dest.suffix
        i = 1
        while (out_dir / f"{stem} ({i}){suffix}").exists():
            i += 1
        dest = out_dir / f"{stem} ({i}){suffix}"

    print(f"받는 중: {file_name} ({human(file_size)}) -> {dest}")

    received = 0
    start = time.time()
    last_report = start
    with dest.open("wb") as f:
        while received < file_size:
            to_read = min(RECV_BUF, file_size - received)
            chunk = sock.recv(to_read)
            if not chunk:
                raise ConnectionError(
                    f"연결이 조기 종료됨: {human(received)}/{human(file_size)}만 받음"
                )
            f.write(chunk)
            received += len(chunk)

            now = time.time()
            if now - last_report >= 0.5 or received == file_size:
                elapsed = max(now - start, 1e-6)
                speed = received / elapsed
                pct = received / file_size * 100 if file_size else 100
                print(
                    f"\r받는 중: {human(received)}/{human(file_size)} "
                    f"({pct:5.1f}%)  {human(speed)}/s",
                    end="",
                    flush=True,
                )
                last_report = now

    print()
    elapsed = max(time.time() - start, 1e-6)
    print(f"완료: {dest} — {elapsed:.1f}초, 평균 {human(file_size/elapsed)}/s")
    return dest


def main() -> None:
    parser = argparse.ArgumentParser(description="로컬망 파일 수신 (1단계 프로토타입)")
    parser.add_argument("host", help="윈도우(송신) PC의 IP 주소")
    parser.add_argument("--port", type=int, default=52000, help="접속 포트 (기본: 52000)")
    parser.add_argument("--out", type=Path, default=Path("./received"), help="저장할 폴더 (기본: ./received)")
    args = parser.parse_args()

    print(f"접속 중... {args.host}:{args.port}")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.connect((args.host, args.port))
        except (ConnectionRefusedError, TimeoutError, OSError) as e:
            print(f"오류: 접속 실패 — {e}", file=sys.stderr)
            print("확인: 같은 네트워크인지, IP/포트가 맞는지, 송신측 방화벽이 포트를 허용하는지", file=sys.stderr)
            sys.exit(1)

        print("연결됨")
        try:
            receive_file(sock, args.out)
        except ConnectionError as e:
            print(f"\n오류: {e}", file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    main()
