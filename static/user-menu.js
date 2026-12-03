(function () {
  var menu = document.getElementById("user-menu");
  var trigger = document.getElementById("user-menu-trigger");
  var dropdown = document.getElementById("user-menu-dropdown");
  if (!menu || !trigger || !dropdown) return;

  function setOpen(open) {
    dropdown.hidden = !open;
    trigger.setAttribute("aria-expanded", open ? "true" : "false");
  }

  function isOpen() {
    return !dropdown.hidden;
  }

  trigger.addEventListener("click", function (event) {
    event.stopPropagation();
    setOpen(!isOpen());
  });

  document.addEventListener("click", function (event) {
    if (isOpen() && !menu.contains(event.target)) {
      setOpen(false);
    }
  });

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && isOpen()) {
      setOpen(false);
      trigger.focus();
    }
  });
})();
