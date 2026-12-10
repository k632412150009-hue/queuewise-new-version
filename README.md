# QueueWise – Tối ưu thời gian nghỉ giữa các tiết học

Ứng dụng web giúp sinh viên chọn quán ăn **kịp mua và ăn rồi quay lại lớp đúng giờ** trong khoảng nghỉ giữa hai tiết.
QueueWise không chỉ tìm hàng ngắn nhất, mà tính toàn bộ chuyến đi:

```
tổng thời gian = đi đến quán + chờ xếp hàng + mua/ăn + đi đến lớp tiếp theo
```

Chỉ những quán có `tổng thời gian <= thời gian nghỉ` mới được gợi ý, xếp theo tổng thời gian thấp nhất,
thời gian dư nhiều nhất, rồi thời gian chờ ngắn hơn.

> **Lưu ý quan trọng:** toàn bộ dữ liệu trong thư mục `data/` hiện là **dữ liệu mô phỏng** (`SIMULATED`).
> Ứng dụng luôn ghi rõ điều này và kết quả không phải dự đoán thực tế.

## Chạy trên máy

Cần Python 3.10 trở lên.

```bash
python -m venv .venv
# Windows:   .venv\Scripts\activate
# Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Trình duyệt sẽ mở tại http://localhost:8501.

## Đưa lên GitHub và chạy online (miễn phí)

1. Tạo repository trống trên GitHub (ví dụ `queuewise`), **không** tick thêm README.
2. Trong thư mục dự án:

```bash
git remote add origin https://github.com/<ten-ban>/queuewise.git
git branch -M main
git push -u origin main
```

3. Vào https://share.streamlit.io, đăng nhập bằng GitHub, chọn **Create app**, chọn repository `queuewise`,
   nhánh `main`, file chính `app.py`, rồi **Deploy**. Bạn sẽ nhận được một đường link công khai.

GitHub Pages không chạy được Streamlit (cần máy chủ Python), vì vậy dùng Streamlit Community Cloud như trên.
Mỗi lần `git push`, ứng dụng online tự cập nhật. Workflow `.github/workflows/tests.yml` tự chạy toàn bộ test trên GitHub.

## Cấu trúc

| File | Vai trò |
|---|---|
| `app.py` | Giao diện Streamlit: form nhập, thẻ kết quả, trang Queue Analytics |
| `recommendation.py` | Bộ tính toán: khung giờ 30 phút, ước tính hàng chờ, tổng thời gian, lọc và xếp hạng |
| `data_loader.py` | Đọc CSV và kiểm tra dữ liệu (cột, ID, khóa ngoại, số liệu, campus, ngày/thứ, cờ mô phỏng) |
| `data/*.csv` | `locations.csv`, `queue_observations.csv`, `travel_times.csv` |
| `test_*.py` | Test cho engine, bộ kiểm tra dữ liệu và giao diện |
| `.streamlit/config.toml` | Màu và giao diện chung |

## Chạy test

```bash
python -m unittest discover -v
```

## Quy tắc xử lý dữ liệu

- Thiếu dữ liệu **không bao giờ** được thay bằng 0. Quán thiếu dữ liệu bị loại và ghi rõ lý do.
- Thời gian chờ là trung bình cùng quán, cùng thứ, cùng khung 30 phút. Cần ít nhất 3 lượt quan sát;
  nếu thiếu, dùng trung bình cùng khung giờ ở các ngày khác và gắn nhãn *ước tính dự phòng*.
- Đường đi có hướng (A→B khác B→A) và không bao giờ ghép hai campus.
- Nếu dữ liệu không qua kiểm tra, ứng dụng hiện lỗi và dừng thay vì gợi ý sai.

## Giả định và giới hạn

- Mỗi campus hiện chỉ có 1 lớp học trong dữ liệu, nên lớp hiện tại và lớp tiếp theo giống nhau.
- Dữ liệu hàng chờ chỉ có từ 10:30 đến 14:29, thứ Hai đến thứ Sáu. Ngoài khoảng này ứng dụng báo chưa có dữ liệu.
- Mỗi tổ hợp quán, thứ, khung giờ chỉ có 3 lượt quan sát, nên trung bình có thể dao động nhiều.
  Biểu đồ Queue Analytics chỉ mang tính khám phá.
- Giờ hiện tại do người dùng chọn (mặc định 11:30), ứng dụng không dùng đồng hồ ẩn.

## Thay bằng dữ liệu thật

Giữ nguyên tên file và tên cột, thay nội dung CSV trong `data/`. Với dữ liệu thật, đặt `is_simulated = FALSE`
và `data_source` khác `SIMULATED`; bộ kiểm tra sẽ báo lỗi nếu hai cột này không khớp.
