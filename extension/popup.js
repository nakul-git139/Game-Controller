document.addEventListener("DOMContentLoaded", () => {
  const serverDot = document.getElementById("server-dot");
  const serverStatus = document.getElementById("server-status");
  const phoneDot = document.getElementById("phone-dot");
  const phoneStatus = document.getElementById("phone-status");
  const steerVal = document.getElementById("steer-val");
  const throttleVal = document.getElementById("throttle-val");
  const brakeVal = document.getElementById("brake-val");
  const btnOpenTest = document.getElementById("btn-open-test");

  btnOpenTest.addEventListener("click", () => {
    chrome.tabs.create({ url: "http://127.0.0.1:8765/test" });
  });

  function updateStatus() {
    chrome.runtime.sendMessage({ type: "GET_STATUS" }, (response) => {
      if (chrome.runtime.lastError || !response) {
        serverDot.className = "dot disconnected";
        serverStatus.className = "status-val red";
        serverStatus.textContent = "OFFLINE";

        phoneDot.className = "dot disconnected";
        phoneStatus.className = "status-val red";
        phoneStatus.textContent = "OFFLINE";
        return;
      }

      // Server status
      if (response.wsConnected) {
        serverDot.className = "dot connected";
        serverStatus.className = "status-val green";
        serverStatus.textContent = "CONNECTED";
      } else {
        serverDot.className = "dot disconnected";
        serverStatus.className = "status-val red";
        serverStatus.textContent = "OFFLINE";
      }

      // Phone status
      if (response.phoneConnected) {
        phoneDot.className = "dot connected";
        phoneStatus.className = "status-val green";
        phoneStatus.textContent = "ACTIVE";
      } else {
        phoneDot.className = "dot disconnected";
        phoneStatus.className = "status-val red";
        phoneStatus.textContent = "WAITING";
      }

      // Live Telemetry
      if (response.state) {
        const s = response.state.axes && response.state.axes[0] !== undefined ? response.state.axes[0] : 0;
        steerVal.textContent = (s >= 0 ? "+" : "") + Number(s).toFixed(2);

        const buttons = response.state.buttons || [];
        const b = buttons[6] !== undefined ? buttons[6] : 0;
        const t = buttons[7] !== undefined ? buttons[7] : 0;
        throttleVal.textContent = Math.round(t * 100) + "%";
        brakeVal.textContent = Math.round(b * 100) + "%";
      }
    });
  }

  updateStatus();
  setInterval(updateStatus, 300);
});
