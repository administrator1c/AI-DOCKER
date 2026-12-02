# V1.3 — Fix pkg_resources

Log V1.2 installed setuptools 84.2.1, which does not provide pkg_resources. Pin setuptools 80.9.0 in Dockerfile and requirements.txt, and verify imports before the AI smoke test. Replace these two files on GitHub, commit, and run the existing workflow. All AI settings remain unchanged. Docker build has not been executed locally.

# LUNARIS Audio to MIDI Studio

Web tiếng Việt, audio sang MIDI đa track. AI Full: Demucs htdemucs_6s tách vocal, bass, piano, guitar, other và drums; Basic Pitch 0.4.0 nhận diện nốt có cao độ. Drums dùng heuristic phổ tần tại onset (kick/snare/hat), không phải classifier AI. Other không tách riêng lead/pluck/pad. Quick chỉ nhận diện cao độ toàn bài. Không đảm bảo đúng mọi nốt, tiếng nhạc cụ hoặc BPM. BPM là một giá trị toàn bài, không phải tempo map. Không giữ pitch bend trong bản MIDI xuất này. Quantize tùy chọn căn lưới theo mốc 0 giây, mặc định tắt. MIDI CC7/CC10, velocity và General MIDI program chỉ là thiết lập tham khảo, không tái tạo mixing audio gốc.

## Chạy Docker trên máy tính / VPS
Cần Docker, Internet để tải thư viện và model, RAM 8 GB trở lên khuyến nghị (full), đủ ổ đĩa. Không cần GPU. Tại thư mục chứa Dockerfile:

```sh
docker build -t lunaris-midi .
docker run --rm -p 8000:8000 -e ACCESS_TOKEN=my-private-code lunaris-midi
```

Mở http://localhost:8000, nhập mã truy cập `my-private-code`. Đổi mã này nếu triển khai công khai. Lần đầu Full tải model Demucs tự động. Chế độ CPU có thể chậm. Để mở trên iPhone cùng Wi-Fi, truy cập địa chỉ IP LAN máy tính cổng 8000; cho phép firewall khi cần.

## Chỉ chạy Quick (nhẹ hơn)

```sh
docker build --build-arg INSTALL_FULL=0 -t lunaris-midi-quick .
docker run --rm -p 8000:8000 -e ENABLE_FULL=0 -e MAX_SECONDS=90 lunaris-midi-quick
```

## Chạy Python (không Docker)
Cài Python 3.10 (khuyến nghị Linux x86_64), FFmpeg có trong PATH. Tạo venv và kích hoạt.

```sh
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install torch==2.5.1 torchaudio==2.5.1 --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements-full.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8000 --workers 1
```
Trên macOS cài PyTorch theo hướng dẫn chính thức thay vì CPU index Linux/Windows. Quick: bỏ bước torch, dùng requirements.txt và đặt ENABLE_FULL=0.

## Render / GitHub
1. Giải nén ZIP source, đưa **các file bên trong** lên root repository GitHub. Không chỉ upload ZIP.
2. Render > New > Web Service, kết nối repo, chọn Docker runtime (hoặc dùng Blueprint với render.yaml).
3. Bản Full cần RAM đủ, khuyến nghị 8 GB. render.yaml sử dụng `2c-8g` (gói trả phí, 8 GB RAM, cấu hình khuyến nghị cho Full). Không dùng Blueprint nếu không muốn tạo dịch vụ tính phí. Kiểm tra giá trước khi tạo.
4. Environment: ACCESS_TOKEN đặt mã riêng, MAX_SECONDS=420. Render cấp PORT tự động. Chỉ chạy 1 worker.
5. Deploy rồi mở URL Render. Nếu dùng Blueprint, xem ACCESS_TOKEN được tạo trong Environment và nhập vào web.

Render Free chỉ 512 MB RAM, không phù hợp AI Full; Quick cũng không được bảo đảm vừa RAM hoặc thời gian xử lý. GitHub Pages không chạy backend Python. Có thể chạy tại PC hoặc VPS và dùng trình duyệt iPhone để truy cập.

## Kết quả
`LUNARIS_Multitrack.mid`, từng track `.mid`, `info.json` và `LUNARIS_MIDI_Pack.zip`. Chỉ xuất track có nốt; không tạo track giả nếu model không nhận diện. Giải nén ZIP rồi import MIDI riêng vào Piano Roll của FL Studio Mobile, gán DWP / instrument của bạn và cân chỉnh. DAW có thể không giữ CC hoặc patch khi import.

## Giới hạn và vận hành
100 MB / 420 giây theo mặc định; một job mỗi thời điểm; job lưu trong RAM và thư mục tạm; restart làm mất job; file nguồn/stems xóa sau xử lý, kết quả được dọn khoảng 1 giờ. Đặt ACCESS_TOKEN khi public; không phải hệ thống đa người dùng production; cần reverse proxy giới hạn request size, rate limit, TLS, persistent queue và xác thực nếu mở dịch vụ cho nhiều người. Model tải lần đầu; không bao gồm weights trong ZIP.

## Kiểm thử
`python -m unittest test_engine` kiểm tra logic MIDI và API bằng mock, không cần tải model. Kiểm thử AI thực tế cần cài dependencies, FFmpeg và model trên máy triển khai.

Tham khảo: https://github.com/spotify/basic-pitch ; https://github.com/facebookresearch/demucs ; https://render.com/docs/compute-plans

## Docker fix V1.2
Replace the repository-root Dockerfile, requirements.txt, requirements-full.txt and .github/workflows/docker.yml. Demucs 4.1.0 uses a different dependency stack; CPU PyTorch 2.8.0 is installed separately. Docker build checks model initialization and CLI import. GitHub Actions exports full build log as artifact. No live Docker build was performed in the authoring environment.
