const upload = document.querySelector(".etterna-upload");

if (upload) {
  const button = upload.querySelector("button");
  const input = upload.querySelector("input");
  const status = upload.querySelector("[role=status]");

  button.addEventListener("click", () => input.click());
  input.addEventListener("change", async () => {
    const file = input.files[0];
    if (!file) return;

    button.disabled = true;
    status.hidden = false;
    status.textContent = "Importing Etterna plays…";
    try {
      const response = await fetch(upload.dataset.uploadPath, {
        method: "POST",
        headers: {
          "Content-Type": "application/octet-stream",
          "X-Maniahub-Upload": upload.dataset.uploadToken,
        },
        body: file,
      });
      const result = await response.json();
      if (!response.ok) {
        status.textContent = result.error || "Could not import the save.";
        return;
      }
      window.location.reload();
    } catch {
      status.textContent = "Could not import the save. Try again.";
    } finally {
      button.disabled = false;
      input.value = "";
    }
  });
}
