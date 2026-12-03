const dialog = document.querySelector("#comparison-dialog");
const form = dialog.querySelector("form");
const search = dialog.querySelector("#comparison-search");
const submit = dialog.querySelector("#compare-btn");
const feedback = dialog.querySelector("#comparison-feedback");
const empty = dialog.querySelector(".dialog-empty");
const groups = [...dialog.querySelectorAll("[data-options-category]")];
let activeGroup;

function searchText(value) {
    return value.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase().trim();
}

function filterOptions() {
    const query = searchText(search.value);
    let matches = 0;
    for (const option of activeGroup.querySelectorAll(".dialog-option")) {
        option.hidden = !searchText(option.querySelector("span").textContent).includes(query);
        if (!option.hidden) {
            matches += 1;
        }
    }
    empty.hidden = matches > 0;
}

function updateSelection() {
    const options = [...activeGroup.querySelectorAll('input[name="ids"]')];
    const selected = options.filter((option) => option.checked).length;
    for (const option of options) {
        option.disabled = selected >= 3 && !option.checked;
    }
    submit.disabled = selected < 2;
    feedback.textContent = `${selected} de até 3 selecionados. Escolha pelo menos 2 produtos.`;
}

for (const trigger of document.querySelectorAll("[data-compare-category]")) {
    trigger.addEventListener("click", () => {
        form.reset();
        for (const group of groups) {
            const active = group.dataset.optionsCategory === trigger.dataset.compareCategory;
            group.hidden = !active;
            group.disabled = !active;
            if (active) {
                activeGroup = group;
            }
        }
        filterOptions();
        updateSelection();
        dialog.showModal();
    });
}

search.addEventListener("input", filterOptions);
form.addEventListener("change", updateSelection);
dialog.querySelector(".dialog-close").addEventListener("click", () => dialog.close());
