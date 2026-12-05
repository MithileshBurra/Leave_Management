document.querySelectorAll("[data-autosubmit]").forEach((control) => {
  control.addEventListener("change", () => control.form.requestSubmit());
});

document.querySelector("[data-print]")?.addEventListener("click", () => window.print());

const form = document.querySelector("[data-leave-form]");
if (form) {
  const start = form.elements.start;
  const end = form.elements.end;
  const message = form.querySelector("[data-leave-count]");
  let preview;
  const updatePreview = async () => {
    preview?.abort();
    preview = new AbortController();
    try {
      const query = new URLSearchParams({ start: start.value, end: end.value });
      const response = await fetch("/leave-preview/?" + query, { signal: preview.signal });
      if (!response.ok) return;
      const { days } = await response.json();
      message.textContent = days === null
        ? "Choose a valid date range to see scheduled working days."
        : days + " scheduled working day" + (days === 1 ? "" : "s");
    } catch (error) {
      if (error.name !== "AbortError") message.textContent = "Working days will be checked when you submit.";
    }
  };
  start.addEventListener("change", () => {
    if (end.value < start.value) end.value = start.value;
    updatePreview();
  });
  end.addEventListener("change", updatePreview);
  updatePreview();
}

const counter = document.querySelector("[data-unread]");
const toast = document.querySelector("[data-notification-toast]");
if (counter && toast) {
  toast.querySelector("button").addEventListener("click", () => { toast.hidden = true; });
  setInterval(async () => {
    if (document.hidden) return;
    try {
      const response = await fetch("/notifications/count/", { cache: "no-store" });
      if (!response.ok || response.redirected) return;
      const { unread } = await response.json();
      if (unread > Number(counter.textContent)) toast.hidden = false;
      counter.textContent = unread;
      counter.hidden = unread === 0;
    } catch {
      // The next poll can recover from a temporary connection error.
    }
  }, 3000);
}

const clock = document.querySelector("[data-clock]");
if (clock) {
  const clockFormat = new Intl.DateTimeFormat("en-IN", {
    hour: "numeric", minute: "2-digit", hour12: true, timeZone: clock.dataset.timezone,
  });
  const updateClock = () => { clock.textContent = clockFormat.format(new Date()); };
  updateClock();
  setInterval(updateClock, 1000);
}
