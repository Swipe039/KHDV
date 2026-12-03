document.querySelectorAll("form[data-run-schedule]").forEach((form) => {
  form.addEventListener("submit", () => {
    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;
    button.textContent = "Đang xếp lịch…";
    form.setAttribute("aria-busy", "true");
    document.getElementById("run-progress").textContent = "Bộ giải đang xử lý. Kết quả sẽ hiện khi hoàn tất.";
  });
});
