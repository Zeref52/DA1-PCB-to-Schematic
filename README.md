# DA1-PCB-to-Schematic

Đồ án 1 – Trường Điện – Điện tử, ĐHBK Hà Nội. GVHD: TS. Đào Việt Hùng.
Nhóm: Nguyễn Thành Đạt (20233305), Nguyễn Ngọc Hà (20233376).

**Phần mềm hỗ trợ vẽ lại schematic từ PCB** (thiết kế ngược mạch in 2 lớp). Hai kiểu đầu vào:

| Nhánh | Đầu vào | Đầu ra |
|---|---|---|
| Gerber | File .zip: Gerber X2 (2 lớp đồng), file khoan, file vị trí linh kiện, courtyard | Netlist, schematic có dây nối, điểm đánh giá |
| Ảnh chụp | 2 ảnh chụp bo thật (mặt trên, mặt dưới) | Linh kiện, chân, đảo đồng, via, net được đánh số; đường đi của từng net; schematic có dây nối |

## Cài đặt

```
python -m venv .venv
.venv\Scripts\activate          (Windows)   |   source .venv/bin/activate   (Linux/macOS)
pip install -r requirements.txt
```

## Chạy

| Việc | Lệnh |
|---|---|
| Giao diện web | `python -m src.web.app` rồi mở http://127.0.0.1:5000 (Gerber) hoặc http://127.0.0.1:5000/image (ảnh chụp) |
| Nhánh Gerber bằng dòng lệnh | `python run.py data/boards/ecc83/gerber` |
| Nhánh ảnh bằng dòng lệnh | `python run_image.py <thư mục có top.jpg, bottom.jpg, meta.json>` |
| Tạo ảnh thử có đáp án | `python tools/make_photos.py data/boards/sonde_xilinx/gerber out/sonde [green\|bare\|populated]` |
| Chấm điểm ảnh thử | `python tools/eval_photos.py out/sonde` |
| Kiểm thử tự động | `pytest -q` |

## Quy trình nhánh ảnh chụp

1. Chụp mặt trên; lật bo **trái ↔ phải** (quanh trục dọc) rồi chụp mặt dưới. Chụp thẳng góc, đủ sáng, tránh chói.
2. Bấm 4 góc bo trên mỗi ảnh (trên-trái → trên-phải → dưới-phải → dưới-trái). Có kính lúp, kéo để chỉnh.
3. Nắn thẳng ảnh; kiểm tra mặt nạ đồng, chỉnh ngưỡng/kênh màu nếu cần.
4. Khoanh từng linh kiện và đặt tên (R1, U1…); bấm chọn chân 1 nếu cần; dùng cọ tô/xoá đồng để sửa chỗ nhận sai.
5. Phân tích → xem đảo đồng (T1… mặt trên, B1… mặt dưới), via (V1…), net (N1…), đường đi, schematic; tải JSON/CSV/SVG/netlist KiCad.
6. Tab **Kiểm tra** (giống ERC/DRC): báo linh kiện 2 chân bị chập, net chỉ 1 chân, chân hở, net lớn bất thường, chân chưa thuộc
   linh kiện. Bấm một dòng để tô sáng chỗ lỗi; dòng **gợi ý nối** (đường đồng bị vệt in lụa cắt) có nút *Nối thử* để tô đồng và
   phân tích lại.
7. Xem bo theo **Trên / Dưới / Hai mặt** (cạnh nhau, tô sáng đồng bộ) hoặc **Nhìn xuyên** (chồng mặt dưới lên mặt trên, kéo thanh
   độ trong). Ô tìm kiếm nhận tên net, chân (U1.7) hoặc linh kiện (U1).
8. Bấm ✎ cạnh net để đặt tên (GND, VCC, +5V…): schematic vẽ ký hiệu mass/nguồn, netlist dùng tên mới. Tên gắn vào chân nên
   phân tích lại vẫn giữ; nhớ **Lưu cấu hình** để dùng lần sau.

## Cấu trúc mã nguồn

```
src/core/        nhánh Gerber: loader, geometry (đảo đồng), netlist (tìm net, gán linh kiện), evaluate (chấm điểm),
                 check (kiểm tra netlist, đặt tên net – dùng chung hai nhánh), export (netlist KiCad)
src/image/       nhánh ảnh: segment (nắn thẳng, tách đồng/pad/lỗ), analyze (ghép hai mặt, đánh số, đường đi), render (ảnh chú thích)
src/schematic/   render (schematic nhãn net), wired (schematic có dây nối)
src/web/         Flask API + giao diện
tools/           tạo ảnh thử từ Gerber, chấm điểm nhánh ảnh
tests/           kiểm thử tự động
data/boards/     bo mẫu KiCad (ecc83, sonde_xilinx)
```
