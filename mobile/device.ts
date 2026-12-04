import { Platform } from "react-native";
import * as DocumentPicker from "expo-document-picker";
import * as Sharing from "expo-sharing";
import { File, Paths } from "expo-file-system";

export async function pickFile() {
  const result = await DocumentPicker.getDocumentAsync({
    type: ["image/*", "application/pdf"],
    copyToCacheDirectory: true,
    multiple: false,
    base64: false,
  });
  if (result.canceled) return null;
  const file = result.assets[0] ?? null;
  if (
    file &&
    ((file.size ?? 0) > 10 * 1024 * 1024 ||
      (file.mimeType &&
        !file.mimeType.startsWith("image/") &&
        file.mimeType !== "application/pdf"))
  ) {
    forgetFiles([file.uri]);
    throw new Error("FILE_UNSUPPORTED");
  }
  return file;
}
export async function downloadText(
  name: string,
  text: string,
  mime = "text/plain",
) {
  if (Platform.OS === "web") {
    const blob = new Blob([text], { type: mime + ";charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    return;
  }
  const file = new File(Paths.cache, name);
  file.write(text);
  if (await Sharing.isAvailableAsync())
    await Sharing.shareAsync(file.uri, { mimeType: mime });
  else throw new Error("SHARING_UNAVAILABLE");
}

export function forgetFiles(uris: string[]) {
  let cleared = true;
  for (const uri of uris) {
    try {
      if (Platform.OS === "web") {
        if (uri.startsWith("blob:")) URL.revokeObjectURL(uri);
      } else if (uri.startsWith(Paths.cache.uri)) {
        const file = new File(uri);
        if (file.exists) file.delete();
      }
    } catch {
      cleared = false;
    }
  }
  return cleared;
}

export async function viewFile(uri: string, mime: string) {
  if (Platform.OS === "web") {
    if (!uri.startsWith("blob:") && !uri.startsWith("data:"))
      throw new Error("LOCAL_FILE_REQUIRED");
    window.open(uri, "_blank", "noopener,noreferrer");
    return;
  }
  await Sharing.shareAsync(uri, { mimeType: mime });
}

const receiptTypes = ["image/jpeg", "image/png", "image/webp", "application/pdf"];

export async function pickReceipt() {
  const result = await DocumentPicker.getDocumentAsync({
    type: receiptTypes,
    copyToCacheDirectory: true,
    multiple: false,
    base64: false,
  });
  const file = result.canceled ? null : result.assets[0];
  if (!file) return null;
  if ((file.size ?? 0) > 10 * 1024 * 1024 || !receiptTypes.includes(file.mimeType ?? "")) {
    forgetFiles([file.uri]);
    throw new Error("FILE_UNSUPPORTED");
  }
  return file;
}

export type ReceiptFile = NonNullable<Awaited<ReturnType<typeof pickReceipt>>>;

export function receiptForm(file: ReceiptFile): FormData {
  const form = new FormData();
  form.append("category", "salary_receipt");
  if (file.file) form.append("file", file.file, file.name);
  else if (Platform.OS !== "web") {
    form.append("file", { uri: file.uri, name: file.name, type: file.mimeType } as unknown as Blob);
  } else throw new Error("FILE_UNSUPPORTED");
  return form;
}

export async function downloadPrivate(
  response: Response,
  filename: string,
  allowedTypes: string[],
  signal: AbortSignal,
) {
  const mimeType = response.headers.get("Content-Type")?.split(";")[0]?.trim();
  if (!mimeType || !allowedTypes.includes(mimeType)) throw new Error("DOWNLOAD_UNAVAILABLE");
  if (Platform.OS === "web") {
    const blob = await response.blob();
    if (signal.aborted) return;
    const url = URL.createObjectURL(blob);
    try {
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      link.click();
    } finally {
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }
    return;
  }
  const bytes = new Uint8Array(await response.arrayBuffer());
  if (signal.aborted) return;
  if (!(await Sharing.isAvailableAsync())) throw new Error("SHARING_UNAVAILABLE");
  if (signal.aborted) return;
  const file = new File(Paths.cache, filename);
  try {
    file.write(bytes);
    await Sharing.shareAsync(file.uri, { mimeType, dialogTitle: filename });
  } finally {
    if (file.exists) file.delete();
  }
}
