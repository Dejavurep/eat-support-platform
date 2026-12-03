"use strict";
(() => {
  let detected = "";
  try { detected = Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch (_) {}
  if (detected) {
    document.querySelectorAll('input[name="detected_zone"]').forEach(input => { input.value = detected; });
    const offer = document.getElementById("timezone-offer");
    if (offer && detected !== offer.dataset.selected && detected !== offer.dataset.dismissed) {
      document.getElementById("detected-zone-label").textContent = detected;
      offer.hidden = false;
    }
  }
  document.querySelectorAll(".category-picker").forEach(select => {
    const field = select.closest("form").querySelector(".new-category-field");
    const input = field.querySelector("input");
    const update = () => { field.hidden = select.value !== "__new__"; input.required = !field.hidden; };
    select.addEventListener("change", update);
    update();
  });
})();
