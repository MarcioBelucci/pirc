const checkboxes = document.querySelectorAll('input[name="ids"]');
const button = document.querySelector('#compare-btn');
const feedback = document.querySelector('#comparison-feedback');

function updateButton() {
  const checked = [...checkboxes].filter((control) => control.checked);
  const categories = new Set(checked.map((control) => control.dataset.category));
  const mixedCategories = categories.size > 1;
  button.disabled = checked.length < 2 || checked.length > 3 || mixedCategories;
  feedback.textContent = mixedCategories
    ? 'Para comparar, mantenha selecionados apenas produtos da mesma categoria.'
    : '';
}

checkboxes.forEach((control) => {
  control.addEventListener("change", updateButton);
});

updateButton();
