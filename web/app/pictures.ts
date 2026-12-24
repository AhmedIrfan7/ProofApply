/** Prepares screenshots in the browser, so that small text stays readable for the AI model. */

const WIDEST = 1400;
const TALLEST = 1200;
const OVERLAP = 160;
const MOST_PARTS = 8;

/**
 * Cuts long screenshots into parts that overlap a little. Drawing them again also removes
 * hidden details, such as where a photo was taken.
 */
export async function prepare(files: File[]): Promise<string[]> {
  const parts: string[] = [];
  for (const file of files) {
    let image: ImageBitmap;
    try {
      image = await createImageBitmap(file);
    } catch {
      throw new Error(`We could not open ${file.name}. Choose a PNG or JPEG picture`);
    }
    const scale = Math.min(1, WIDEST / image.width);
    const width = Math.round(image.width * scale);
    const height = Math.round(image.height * scale);
    for (let top = 0; top === 0 || top + OVERLAP < height; top += TALLEST - OVERLAP) {
      const canvas = document.createElement("canvas");
      canvas.width = width;
      canvas.height = Math.min(TALLEST, height - top);
      const pen = canvas.getContext("2d");
      if (!pen) throw new Error("Your browser cannot open pictures here");
      // Pictures with a see-through background would turn black.
      pen.fillStyle = "white";
      pen.fillRect(0, 0, canvas.width, canvas.height);
      pen.drawImage(image, 0, -top, width, height);
      parts.push(canvas.toDataURL("image/jpeg", 0.92).replace(/^.*,/, ""));
    }
    image.close();
  }
  if (parts.length > MOST_PARTS) {
    throw new Error("These screenshots are too long. Choose fewer, or paste the text instead");
  }
  return parts;
}
