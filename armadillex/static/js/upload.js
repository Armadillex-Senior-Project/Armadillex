// Upload page: sends the files in the background so the page stays put, and shows a progress bar
// with the percentage, time left, and how long the upload took
// One file or several can be picked. The server checks the format after the upload and the result is shown as a success or error message
// Upload stays greyed out until a file is picked, and Analyze until the files have finished uploading
//
// The flow on this page:
//   1. pick files       -> Upload turns on (the "change" listener)
//   2. click Upload     -> the files are sent with XMLHttpRequest so the bar can show progress (the form "submit" listener)
//   3. server answers   -> a green message for the uploaded files, a red box for rejected ones, and Analyze turns on (the "load" listener)
//   4. click Analyze    -> analyze-form posts the upload ids to /dashboard/analyze, and the server opens the results page

// The parts of upload.html this script uses, found by their id
const form = document.getElementById("upload-form");
const input = form.querySelector('input[type="file"]');
const button = form.querySelector('input[type="submit"]'); // the Upload button
const analyzeForm = document.getElementById("analyze-form");
const analyzeButton = document.getElementById("analyze-button");
const progress = document.getElementById("upload-progress");
const bar = document.getElementById("progress-bar");
const percent = document.getElementById("progress-percent");
const timeText = document.getElementById("progress-time");
const message = document.getElementById("upload-message");
const rejected = document.getElementById("upload-rejected");

// the max upload size, written into the page by the server (data-max-bytes="..." on the form)
const maxBytes = Number(form.dataset.maxBytes);

// Shows text in the message box. type "success" makes it green, "error" makes it red, nothing leaves it plain
function showMessage(text, type) {
  message.textContent = text;
  message.className = "upload-message" + (type ? " " + type : "");
}

// Lists rejected files, one per line, in the red box under the success message. Hidden when errors is empty
function showRejected(errors) {
  rejected.textContent = errors.join("\n");
  rejected.hidden = !errors.length;
}

// Moves the progress bar to pct percent (0 to 100)
function setProgress(pct) {
  bar.style.width = pct + "%";
  bar.setAttribute("aria-valuenow", pct); // tells screen readers how far along it is
  percent.textContent = pct + "%";
}

// Turns seconds into readable text, EX: 4.5 becomes "4.50 s", 90 becomes "1 min 30 s"
function formatSeconds(seconds) {
  if (seconds < 60) return seconds.toFixed(seconds < 10 ? 2 : 1) + " s";
  const minutes = Math.floor(seconds / 60);
  return minutes + " min " + Math.round(seconds % 60) + " s";
}

// Turns a number of bytes into readable text, EX: 2048 becomes "2.0 KB"
function formatBytes(bytes) {
  const units = ["B", "KB", "MB", "GB"];
  let i = 0;
  while (bytes >= 1024 && i < units.length - 1) {
    bytes /= 1024;
    i++;
  }
  return (i === 0 ? bytes : bytes.toFixed(1)) + " " + units[i];
}

// "app.txt" for one file, "3 files" for several
function describeFiles(files) {
  return files.length === 1 ? files[0].name : files.length + " files";
}

// Splits the picked files into ones small enough to upload, and a message for each one that is too large
// The max size is for EACH file. A file over it is never sent (so a huge file is not uploaded just to be rejected),
// and the other files are still uploaded. The format is checked by the server
function splitFiles(files) {
  const ok = [];
  const tooBig = [];
  for (const file of files) {
    if (file.size > maxBytes) {
      tooBig.push(file.name + " was rejected. It is larger than " + form.dataset.maxSize + ", the max size for each file.");
    } else {
      ok.push(file);
    }
  }
  return { ok, tooBig };
}

// Fills the Analyze form with one hidden "upload" field per uploaded file, or greys Analyze out when ids is empty
// EX: ids [4, 5] gives <input type="hidden" name="upload" value="4"> and one for 5, so Analyze sends both
function setAnalyze(ids) {
  analyzeForm.replaceChildren(); // remove the fields from the last upload
  for (const id of ids) {
    const field = document.createElement("input");
    field.type = "hidden";
    field.name = "upload";
    field.value = id;
    analyzeForm.append(field);
  }
  analyzeButton.disabled = !ids.length;
}

// Upload starts greyed out because no file is picked yet
button.disabled = !input.files.length;

// Clear the last result when new files are picked. Analyze waits until the new files are uploaded
input.addEventListener("change", () => {
  button.disabled = !input.files.length;
  progress.hidden = true;
  showMessage("", "");
  showRejected([]);
  setAnalyze([]);
});

// Analyze posts normally and the server goes to the results page when Logstash is done
// This only updates the page while the server works, so the user knows to wait
analyzeForm.addEventListener("submit", () => {
  analyzeButton.value = "Analyzing…";
  analyzeButton.setAttribute("aria-busy", "true"); // shows the "busy" cursor (see .btn[aria-busy] in style.css)
  // disabled after this event, so the form still submits
  setTimeout(() => {
    analyzeButton.disabled = true;
    button.disabled = true;
    input.disabled = true;
  });
  const count = analyzeForm.elements.length; // one hidden field per file
  showMessage(
    "Sending " + (count === 1 ? "the file" : count + " files") + " through Logstash and breaking " +
      (count === 1 ? "it" : "them") + " down. Big files can take a while…"
  );
});

// Upload: sends the files in the background instead of letting the form reload the page
form.addEventListener("submit", (event) => {
  event.preventDefault(); // stop the normal form post; XMLHttpRequest below sends it instead

  if (!input.files.length) {
    progress.hidden = true;
    showMessage("Please choose a file to upload.", "error");
    return;
  }

  // files: the ones that will be uploaded. tooBig: messages for files over the max size, shown in the red box
  const { ok: files, tooBig } = splitFiles(Array.from(input.files));
  if (!files.length) {
    progress.hidden = true;
    showMessage(tooBig.join("\n"), "error");
    showRejected([]);
    return;
  }

  const xhr = new XMLHttpRequest();
  let start; // when the upload started, used for the time left and how long it took

  // upload.progress fires as bytes leave the browser, which is what the bar and time left are based on
  xhr.upload.addEventListener("progress", (e) => {
    if (!e.lengthComputable) return;
    const fraction = e.loaded / e.total; // 0 to 1
    const elapsed = (performance.now() - start) / 1000;
    setProgress(Math.floor(fraction * 100));

    if (fraction >= 1) {
      // every byte is sent; the server is now checking and saving the files
      timeText.textContent = "Saving…";
    } else if (elapsed > 0.3 && e.loaded > 0) {
      // time left = time so far x (part left / part done). Waits 0.3 s first so the guess is not wild
      timeText.textContent = "About " + formatSeconds((elapsed * (1 - fraction)) / fraction) + " left";
    }
  });

  // load: the server answered (with success or an error)
  xhr.addEventListener("load", () => {
    const elapsed = (performance.now() - start) / 1000;
    const data = xhr.response || {}; // the JSON from upload() in dashboard.py
    button.disabled = false;
    button.removeAttribute("aria-busy");

    // at least one file was uploaded
    if (xhr.status === 200 && data.filenames) {
      const total = files.reduce((sum, file) => sum + file.size, 0);
      const them = data.filenames.length === 1 ? "it" : "them";
      setProgress(100);
      timeText.textContent = "Took " + formatSeconds(elapsed);
      showMessage(
        "Uploaded " + data.filenames.join(", ") + " (" + formatBytes(total) + ") in " + formatSeconds(elapsed) +
          ". Click Analyze to send " + them + " through Logstash.",
        "success"
      );
      // files the server rejected (wrong format) go in their own red box, with the ones too large to send
      showRejected(tooBig.concat(data.errors));
      form.reset(); // clear the file picker
      button.disabled = true; // nothing picked any more
      setAnalyze(data.upload_ids); // Analyze turns on for the files that were just uploaded
      return;
    }

    // the files finished uploading but the server rejected all of them, so keep the bar and upload time visible
    if (data.error) {
      setProgress(100);
      timeText.textContent = "Took " + formatSeconds(elapsed);
      showMessage(tooBig.concat(data.error).join("\n"), "error");
      return;
    }

    // anything else: the login ran out (login_required sent the browser to the login page) or the server had an error
    progress.hidden = true;
    if (xhr.responseURL.includes("/auth/login")) {
      showMessage("Your session has ended. Please log in again.", "error");
    } else {
      showMessage("Upload failed (error " + xhr.status + "). Please try again.", "error");
    }
  });

  // error: the request never reached the server (Flask is not running, or the network dropped)
  xhr.addEventListener("error", () => {
    button.disabled = false;
    button.removeAttribute("aria-busy");
    progress.hidden = true;
    showMessage("Upload failed. Check that the server is running and try again.", "error");
  });

  xhr.open("POST", form.action);
  // this header tells dashboard.py to answer with JSON instead of a page
  xhr.setRequestHeader("X-Requested-With", "XMLHttpRequest");
  xhr.responseType = "json";

  // reset the page for this upload
  setProgress(0);
  timeText.textContent = "Calculating time left…";
  progress.hidden = false;
  showMessage("Uploading " + describeFiles(files) + "…");
  showRejected([]);
  button.disabled = true;
  button.setAttribute("aria-busy", "true");
  setAnalyze([]);

  start = performance.now();
  // FormData holds the files under the name "logfile", the same as a normal form post
  // only the files under the max size are added, so oversized files are never sent
  const body = new FormData();
  for (const file of files) body.append("logfile", file);
  xhr.send(body);
});
