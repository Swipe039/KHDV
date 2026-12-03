document.querySelectorAll("form[data-run-schedule]").forEach((form) => {
  form.addEventListener("submit", () => {
    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;
    button.textContent = "Đang xếp lịch…";
    form.setAttribute("aria-busy", "true");
    document.getElementById("run-progress").textContent = "Đang xếp lịch…";
  });
});
