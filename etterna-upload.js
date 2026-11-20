const upload = document.querySelector(".etterna-upload");

if (upload) {
  const button = upload.querySelector("button");
  const input = upload.querySelector("input");
  const status = upload.querySelector("[role=status]");

  async function submit(file, parameters = {}) {
    const url = new URL(upload.dataset.uploadPath, window.location.href);
    for (const [key, value] of Object.entries(parameters)) {
      url.searchParams.set(key, value);
    }
    const response = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/octet-stream",
        "X-Maniahub-Upload": upload.dataset.uploadToken,
      },
      body: file,
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Could not process this file.");
    return result;
  }

  button.addEventListener("click", () => input.click());
  input.addEventListener("change", async () => {
    const files = Array.from(input.files);
    if (!files.length) return;

    button.disabled = true;
    status.hidden = false;
    try {
      if (upload.dataset.uploadKind === "charts") {
        let paired = 0;
        const errors = [];
        for (const [index, file] of files.entries()) {
          status.textContent = `Checking chart ${index + 1} of ${files.length}…`;
          try {
            await submit(file, { action: "pair", name: file.name });
            paired++;
          } catch (error) {
            errors.push(`${file.name}: ${error.message}`);
          }
        }
        if (!paired) throw new Error(errors[0]);
        status.textContent = "Recalculating ratings…";
        const result = await submit(null, { action: "calculate" });
        if (errors.length || result.count < result.total) {
          const detail = errors.length ? ` ${errors[0]}` : "";
          status.textContent = `${result.count} of ${result.total} projections available. Reload to see them.${detail}`;
          return;
        }
      } else {
        status.textContent = "Importing Etterna plays…";
        await submit(files[0]);
      }
      window.location.reload();
    } catch (error) {
      status.textContent = error.message || "Could not process the upload. Try again.";
    } finally {
      button.disabled = false;
      input.value = "";
    }
  });
}
