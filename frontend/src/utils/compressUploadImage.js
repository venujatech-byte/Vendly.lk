function loadImageFile(file) {
  return new Promise((resolve, reject) => {
    const image = new Image();
    const objectUrl = URL.createObjectURL(file);
    image.onload = () => {
      URL.revokeObjectURL(objectUrl);
      resolve(image);
    };
    image.onerror = () => {
      URL.revokeObjectURL(objectUrl);
      reject(new Error("The selected review image could not be opened."));
    };
    image.src = objectUrl;
  });
}

export async function compressUploadImage(file) {
  if (!file.type.startsWith("image/")) {
    throw new Error("Attachments must be image files.");
  }

  const image = await loadImageFile(file);
  const maximumSide = 1100;
  const scale = Math.min(1, maximumSide / Math.max(image.width, image.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(image.width * scale));
  canvas.height = Math.max(1, Math.round(image.height * scale));
  canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);

  let quality = 0.78;
  let dataUrl = canvas.toDataURL("image/jpeg", quality);
  // Four images must still fit inside Firestore's 1 MiB document limit.
  while (dataUrl.length > 170_000 && quality > 0.38) {
    quality -= 0.08;
    dataUrl = canvas.toDataURL("image/jpeg", quality);
  }
  if (dataUrl.length > 220_000) {
    throw new Error("This image is too large. Please choose a smaller image.");
  }
  return { type: "image", url: dataUrl };
}
