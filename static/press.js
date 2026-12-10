document.querySelectorAll(".add-form").forEach((form) => {
  const input = form.querySelector('input[name="quantity"]');
  const preview = form.querySelector(".preview");
  const amount = form.querySelector("[data-preview]");
  const update = () => {
    const quantity = Number(input.value) + Number(form.dataset.current);
    if (
      !input.validity.valid ||
      !input.value ||
      !Number.isInteger(quantity) ||
      quantity > 10000
    ) {
      preview.hidden = true;
      return;
    }
    const kopecks =
      quantity * Number(form.dataset.unit) + Number(form.dataset.setup);
    amount.textContent = new Intl.NumberFormat("ru-RU", {
      style: "currency",
      currency: "RUB",
    }).format(kopecks / 100);
    preview.hidden = false;
  };
  input.addEventListener("input", update);
  update();
});
