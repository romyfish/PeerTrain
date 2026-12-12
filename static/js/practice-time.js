(() => {
  const container = document.querySelector("[data-chat-app], .peertrain-review");
  if (!container) return;

  const formatter = new Intl.DateTimeFormat([], {
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
  const selector = "time[data-browser-time]";
  const formatTime = (time) => {
    const instant = new Date(time.dateTime);
    if (Number.isNaN(instant.getTime())) return;
    time.removeAttribute("data-browser-time");
    time.textContent = formatter.format(instant);
  };
  container.querySelectorAll(selector).forEach(formatTime);
  new MutationObserver((changes) => {
    for (const { addedNodes } of changes) {
      for (const node of addedNodes) {
        if (!(node instanceof Element)) continue;
        if (node.matches(selector)) formatTime(node);
        node.querySelectorAll(selector).forEach(formatTime);
      }
    }
  }).observe(container, { childList: true, subtree: true });
})();
