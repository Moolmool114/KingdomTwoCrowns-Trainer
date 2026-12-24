import { StrictMode } from "react"
import { createRoot } from "react-dom/client"
import "./index.css"
import App from "./LiveApp"
import ToolSurface from "./ToolSurface"
import "./components/toolPages.css"

import {installHoverHelp} from './components/hoverHelp'

installHoverHelp()
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {location.pathname.endsWith("/tool.html")?<ToolSurface/>:<App />}
  </StrictMode>
)
