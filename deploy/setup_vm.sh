#!/usr/bin/env bash
# GCP e2-micro (Debian/Ubuntu) 최초 설정. 저장소를 ~/narrative-tracker 에 둔 상태에서 실행.
set -euo pipefail
cd "$(dirname "$0")/.."
sudo apt-get update -y
sudo apt-get install -y python3-venv python3-pip rclone sqlite3
sudo timedatectl set-timezone Asia/Seoul
sudo systemctl restart cron
# e2-micro 는 RAM 1GB: pip 설치 중 메모리 부족을 막기 위해 스왑 1GB 추가 (최초 1회)
if ! swapon --show | grep -q /swapfile; then
  sudo fallocate -l 1G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
fi
python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q .
mkdir -p data/logs
[ -f .env ] || { cp .env.example .env; chmod 600 .env; echo ".env 를 만들었습니다. 키를 채워 넣으세요."; }
echo "다음: (1) .env 채우기 (2) rclone config 로 'gdrive' 원격 만들기 (3) crontab deploy/crontab"
