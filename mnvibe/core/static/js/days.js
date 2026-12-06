// Shows grouped by day: the day's heading becomes a button that hides or
// shows that day's shows. Without JavaScript every day stays open.
document.querySelectorAll(".day > .day-heading").forEach((heading, n) => {
  const shows = heading.nextElementSibling;
  shows.id ||= `day-${n}`;
  const button = document.createElement("button");
  button.type = "button";
  button.className = "day-toggle";
  button.setAttribute("aria-expanded", "true");
  button.setAttribute("aria-controls", shows.id);
  button.append(...heading.childNodes);
  heading.append(button);
  button.addEventListener("click", () => {
    const open = button.getAttribute("aria-expanded") === "true";
    button.setAttribute("aria-expanded", String(!open));
    shows.hidden = open;
  });
});
