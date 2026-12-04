# Triển khai bản demo trên Render

Trong Render Dashboard, chọn **New → Blueprint**, kết nối repository GitHub và chọn nhánh chứa `render.yaml`. Blueprint tạo một Web Service và một cơ sở dữ liệu PostgreSQL cùng khu vực Singapore. Cả hai dùng gói Free.

Render sinh và lưu ba biến bí mật trong phần **Environment** của Web Service.

| Biến | Mục đích |
| --- | --- |
| `DJANGO_SECRET_KEY` | Khóa bí mật của Django. |
| `KHDV_DEMO_ADMIN_PASSWORD` | Mật khẩu ban đầu của tài khoản quản trị `admin`. |
| `KHDV_DEMO_STUDENT_PASSWORD` | Mật khẩu chung của các tài khoản sinh viên giả lập, ví dụ `00000001`. |

Lần khởi động đầu tiên tạo bảng và nạp 60 sinh viên giả lập. Các lần khởi động sau giữ dữ liệu đã lưu trong PostgreSQL. Dữ liệu SQLite trên máy không được sao chép lên Render. Giá trị mật khẩu khởi tạo không xuất hiện trong log triển khai.

Sau khi Render báo **Live**, mở URL của Web Service để đăng nhập. Vào **Environment** để lấy mật khẩu tương ứng. Chỉ chia sẻ mật khẩu sinh viên demo với người cần xem và giữ riêng mật khẩu quản trị.

[Render Postgres Free](https://render.com/docs/free#free-postgres) hết hạn sau 30 ngày. Web Service Free có thể tạm ngủ sau 15 phút không có truy cập.
