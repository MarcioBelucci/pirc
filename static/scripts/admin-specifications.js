const productType = document.querySelector("#category");
const specificationGroups = document.querySelectorAll("[data-specification-type]");

function showSpecificationFields() {
    for (const group of specificationGroups) {
        const active = group.dataset.specificationType === productType.value;
        group.hidden = !active;
        group.disabled = !active;
    }
}

productType.addEventListener("change", showSpecificationFields);
showSpecificationFields();
