function bindProfileAction(action) {
  const button = action.querySelector("button");
  const status = action.querySelector("[role=status]");
  const fileInput = action.querySelector('input[type="file"]');

  async function submit(body, progress) {
    button.disabled = true;
    status.hidden = false;
    status.textContent = progress;
    try {
      const response = await fetch(action.dataset.actionPath, {
        method: "POST",
        headers: {
          "Content-Type": "application/octet-stream",
          "X-Maniahub-Upload": action.dataset.actionToken,
        },
        body,
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Could not update the profile.");
      window.location.reload();
    } catch (error) {
      status.textContent = error.message || "Could not update the profile. Try again.";
    } finally {
      button.disabled = false;
    }
  }

  if (fileInput) {
    button.addEventListener("click", () => fileInput.click());
    fileInput.addEventListener("change", async () => {
      const file = fileInput.files[0];
      if (file) {
        await submit(file, "Importing Etterna plays…");
        fileInput.value = "";
      }
    });
  } else {
    button.addEventListener("click", () => submit(null, "Recalculating the profile…"));
  }
}

for (const action of document.querySelectorAll(".profile-action")) {
  bindProfileAction(action);
}
