import { type ClipboardEvent, useRef, useState } from "react";
import { readPictures } from "./api";
import { prepare } from "./pictures";

/** The text of the job post, typed, pasted or read from screenshots. */
export function JobPost() {
  const text = useRef<HTMLTextAreaElement>(null);
  const [state, setState] = useState<"ready" | "reading" | "check">("ready");
  const [error, setError] = useState("");

  const read = async (files: File[]) => {
    if (!files.length) return;
    setState("reading");
    setError("");
    try {
      const { post } = await readPictures(await prepare(files));
      if (text.current) text.current.value = post;
      setState("check");
    } catch (problem) {
      setError((problem as Error).message);
      setState("ready");
    }
  };

  const paste = (event: ClipboardEvent) => {
    const pictures = [...event.clipboardData.files].filter((file) => file.type.startsWith("image/"));
    if (!pictures.length) return;
    event.preventDefault();
    void read(pictures);
  };

  const reading = state === "reading";
  return (
    <div className="field">
      <label htmlFor="post">Job post</label>
      <small id="post-hint">Paste the whole text, or a screenshot of it.</small>
      <textarea
        id="post"
        name="post"
        ref={text}
        required
        rows={10}
        maxLength={20000}
        readOnly={reading}
        aria-describedby="post-hint post-state"
        onPaste={paste}
      />
      <label className={reading ? "file busy" : "file"}>
        <input
          type="file"
          accept="image/png,image/jpeg,image/webp"
          multiple
          disabled={reading}
          onChange={(event) => {
            void read([...(event.target.files ?? [])]);
            event.target.value = "";
          }}
        />
        {reading ? "Reading the screenshots" : "Choose screenshots"}
      </label>
      <small id="post-state" role="status">
        {state === "check" && "Compare this text with the post. A few words may be wrong."}
      </small>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
