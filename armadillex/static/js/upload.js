// Upload page: sends the file in the background so the page stays put, and shows a progress bar
// with the percentage, time left, and how long the upload took
// Any file can be picked. The server checks the format after the upload and the result is shown as a success or error message

const form = document.getElementById("upload-form");
const input = form.querySelector('input[type="file"]');
const button = form.querySelector('input[type="submit"]');
const progress = document.getElementById("upload-progress");
const bar = document.getElementById("progress-bar");
const percent = document.getElementById("progress-percent");
const timeText = document.getElementById("progress-time");
const message = document.getElementById("upload-message");

const maxBytes = Number(form.dataset.maxBytes);

function showMessage(text, type) {
  message.textContent = text;
  message.className = "upload-message" + (type ? " " + type : "");
}

function setProgress(pct) {
  bar.style.width = pct + "%";
  bar.setAttribute("aria-valuenow", pct);
  percent.textContent = pct + "%";
}

function formatSeconds(seconds) {
  if (seconds < 60) return seconds.toFixed(seconds < 10 ? 2 : 1) + " s";
  const minutes = Math.floor(seconds / 60);
  return minutes + " min " + Math.round(seconds % 60) + " s";
}

function formatBytes(bytes) {
  const units = ["B", "KB", "MB", "GB"];
  let i = 0;
  while (bytes >= 1024 && i < units.length - 1) {
    bytes /= 1024;
    i++;
  }
  return (i === 0 ? bytes : bytes.toFixed(1)) + " " + units[i];
}

// Returns an error message, or null if the file can be uploaded
// Only the size is checked here so an oversized file is not sent just to be rejected; the format is checked by the server
function checkFile(file) {
  if (!file) return "Please choose a file to upload.";
  if (file.size > maxBytes) {
    return file.name + " is too large. The max size is " + form.dataset.maxSize + ".";
  }
  return null;
}

// Clear the last result when a new file is picked
input.addEventListener("change", () => {
  progress.hidden = true;
  showMessage("", "");
});

form.addEventListener("submit", (event) => {
  event.preventDefault();

  const file = input.files[0];
  const error = checkFile(file);
  if (error) {
    progress.hidden = true;
    showMessage(error, "error");
    return;
  }

  const xhr = new XMLHttpRequest();
  let start;

  // upload.progress fires as bytes leave the browser, which is what the bar and time left are based on
  xhr.upload.addEventListener("progress", (e) => {
    if (!e.lengthComputable) return;
    const fraction = e.loaded / e.total;
    const elapsed = (performance.now() - start) / 1000;
    setProgress(Math.floor(fraction * 100));

    if (fraction >= 1) {
      timeText.textContent = "Sending to Logstash…";
    } else if (elapsed > 0.3 && e.loaded > 0) {
      timeText.textContent = "About " + formatSeconds((elapsed * (1 - fraction)) / fraction) + " left";
    }
  });

  xhr.addEventListener("load", () => {
    const elapsed = (performance.now() - start) / 1000;
    const data = xhr.response || {};
    button.disabled = false;

    if (xhr.status === 200 && data.filename) {
      setProgress(100);
      timeText.textContent = "Took " + formatSeconds(elapsed);
      showMessage(
        "Uploaded " + data.filename + " (" + formatBytes(file.size) + ") in " + formatSeconds(elapsed) +
          " and sent " + data.events + " lines to Logstash.",
        "success"
      );
      form.reset();
      return;
    }

    // the file finished uploading but the server rejected its format, so keep the bar and upload time visible
    if (data.error) {
      setProgress(100);
      timeText.textContent = "Took " + formatSeconds(elapsed);
      showMessage(data.error, "error");
      return;
    }

    progress.hidden = true;
    if (xhr.responseURL.includes("/auth/login")) {
      showMessage("Your session has ended. Please log in again.", "error");
    } else {
      showMessage("Upload failed (error " + xhr.status + "). Please try again.", "error");
    }
  });

  xhr.addEventListener("error", () => {
    button.disabled = false;
    progress.hidden = true;
    showMessage("Upload failed. Check that the server is running and try again.", "error");
  });

  xhr.open("POST", form.action);
  xhr.setRequestHeader("X-Requested-With", "XMLHttpRequest");
  xhr.responseType = "json";

  setProgress(0);
  timeText.textContent = "Calculating time left…";
  progress.hidden = false;
  showMessage("Uploading " + file.name + "…");
  button.disabled = true;

  start = performance.now();
  xhr.send(new FormData(form));
});
