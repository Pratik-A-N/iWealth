import { NavLink } from 'react-router-dom'

export default function NavBar() {
  const linkClass = ({ isActive }: { isActive: boolean }) =>
    `px-4 py-2 rounded-md text-sm font-medium transition-colors ${
      isActive
        ? 'bg-blue-600 text-white'
        : 'text-gray-600 hover:text-gray-900 hover:bg-gray-100'
    }`

  return (
    <nav className="bg-white border-b border-gray-200 shadow-sm">
      <div className="max-w-6xl mx-auto px-4 flex items-center gap-2 h-14">
        <span className="font-bold text-lg text-blue-600 mr-4">iWealth</span>
        <NavLink to="/" end className={linkClass}>
          Fund Analysis
        </NavLink>
        <NavLink to="/compare" className={linkClass}>
          Compare
        </NavLink>
        <NavLink to="/portfolio" className={linkClass}>
          Portfolio
        </NavLink>
      </div>
    </nav>
  )
}
