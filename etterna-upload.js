function bindProfileAction(action) {
  const button = action.querySelector("button");
  const status = action.querySelector("[role=status]");
  const fileInput = action.querySelector('input[type="file"]');

  async function request(path, body) {
    const response = await fetch(path, {
      method: "POST",
      headers: {
        "Content-Type": "application/octet-stream",
        "X-Maniahub-Upload": action.dataset.actionToken,
      },
      body,
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Could not update the profile.");
    return result;
  }

  async function indexSongs(selected) {
    const charts = Array.from(selected).filter(file =>
      /\.(sm|ssc)$/i.test(file.name) && file.size > 0 && file.size <= 8 * 1024 * 1024
    );
    if (!charts.length) throw new Error("Choose an Etterna Songs folder or an extracted song pack.");

    let matched = 0;
    let offset = 0;
    while (offset < charts.length) {
      const parts = [];
      let size = 0;
      while (offset < charts.length && parts.length < 64) {
        const chart = charts[offset];
        if (size + chart.size + 4 > 16 * 1024 * 1024) break;
        const length = new DataView(new ArrayBuffer(4));
        length.setUint32(0, chart.size);
        parts.push(length.buffer, chart);
        size += chart.size + 4;
        offset++;
      }
      status.textContent = `Checking chart files (${offset} of ${charts.length})…`;
      const batch = await request(action.dataset.actionPath, new Blob(parts));
      matched += batch.matched;
    }
    if (!matched) throw new Error("No charts in this folder matched your imported Etterna plays.");
    status.textContent = "Recalculating the profile…";
    await request(action.dataset.recalculatePath, null);
  }

  async function indexReplays(selected) {
    const keys = new Set(action.dataset.replayKeys.split(" "));
    const files = Array.from(selected).filter(file =>
      keys.has(file.name) && file.size > 0 && file.size <= 4 * 1024 * 1024
    );
    if (!files.length) throw new Error("No replay files matched your imported Etterna scores.");
    let matched = 0;
    let problem = "";
    for (const [index, file] of files.entries()) {
      status.textContent = `Checking replays (${index + 1} of ${files.length})…`;
      const url = new URL(action.dataset.actionPath, window.location.href);
      url.searchParams.set("score", file.name);
      try {
        await request(url, file);
        matched++;
      } catch (error) {
        problem ||= error.message;
      }
    }
    if (!matched) throw new Error(problem || "No compatible replays were found.");
    status.textContent = "Recalculating the profile…";
    await request(action.dataset.recalculatePath, null);
  }

  async function submit(body, progress) {
    button.disabled = true;
    status.hidden = false;
    status.textContent = progress;
    try {
      if (action.dataset.replayKeys) {
        await indexReplays(body);
      } else if (action.dataset.recalculatePath) {
        await indexSongs(body);
      } else {
        await request(action.dataset.actionPath, body);
      }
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
        const isFolder = Boolean(action.dataset.recalculatePath);
        await submit(isFolder ? fileInput.files : file,
          isFolder ? "Finding chart files…" : "Importing Etterna plays…");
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
