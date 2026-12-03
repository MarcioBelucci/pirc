const productImages = document.querySelectorAll(".product-media img");

function showUnavailableImage(image) {
    image.hidden = true;
    image.nextElementSibling.hidden = false;
}

for (const image of productImages) {
    image.addEventListener("error", () => showUnavailableImage(image));
    if (image.complete && image.naturalWidth === 0) {
        showUnavailableImage(image);
    }
}
