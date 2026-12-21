import type { SVGProps } from 'react'

// Ordiva uses the same slanted planes and clipped corners at map and HUD
// scale. Icons inherit color and line weight from their surrounding control.
type Props = Omit<SVGProps<SVGSVGElement>, 'size'> & { size?: number }
function glyph(path: string) {
  return function Symbol({ size = 24, ...props }: Props) {
    return (
      <svg
        width={size}
        height={size}
        viewBox="0 0 24 24"
        aria-hidden="true"
        focusable="false"
        stroke="currentColor"
        strokeLinejoin="round"
        strokeLinecap="round"
        fill="none"
        {...props}
      >
        <path d={path} />
      </svg>
    )
  }
}

const circle = (x: number, y: number, r: number) =>
  `M${x - r} ${y}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 -${2 * r} 0Z`
const slab = 'M2 8 12 2.5 22 8 12 13.5Z'
const corners = 'M3 8V5L5 3H9M15 3H19L21 5V8M21 16V19L19 21H15M9 21H5L3 19V16'
const compass = 'M12 2V6M22 12H18M12 22V18M2 12H6'
const lens = 'M1.5 12Q12 -3 22.5 12Q12 27 1.5 12Z'
const radio = 'M2 8Q12 0 22 8M5.5 12Q12 6 18.5 12M9 16Q12 13 15 16M12 19V20'
const shield = 'M12 2 21 6 20 13Q19 18 12 22Q5 18 4 13L3 6Z'
export const Diamond = glyph('M12 2 20 11 12 22 4 11Z')
export const Hexagon = glyph('M12 2 21 7 21 17 12 22 3 17 3 7Z')
export const Box = glyph(slab + ' M2 8V17L12 22L22 17V8M12 14V22')
export const Boxes = glyph(
  'M12 2 17 5V11L12 14 7 11V5ZM7 5 12 8 17 5M12 8V14M7 10 2 13V19L7 22 12 19 17 22 22 19V13L17 10M2 13 7 16 12 13 17 16 22 13M7 16V22M17 16V22M12 13V19',
)
export const Layers = glyph(slab + ' M2 12.5 12 18 22 12.5M4 18 12 22 20 18')
export const Layers2 = glyph(slab + ' M2 13 12 18.5 22 13M6 19 12 22 18 19')
export const Layers3 = glyph('M12 2 22 7 12 12 2 7ZM2 12 12 17 22 12M2 17 12 22 22 17')
export const Grid2X2 = glyph('M2 5 5 3H19L22 5V19L19 21H5L2 19ZM12 3V21M2 12H22')
export const Map = glyph('M2 6 9 3 15 6 22 3V18L15 21 9 18 2 21ZM9 3V18M15 6V21')
export const MapPin = glyph('M12 22Q4 14 4 10A8 8 0 1 1 20 10Q20 14 12 22Z' + circle(12, 10, 2.6))
export const Waypoints = glyph(
  'M5 16 11 7 17 16M8 18H16' + circle(5, 18, 2.5) + circle(12, 5, 2.5) + circle(19, 18, 2.5),
)
export const Route = glyph(
  'M7 5H16C22 5 22 12 16 12H8C2 12 2 19 8 19H17M14 16 18 19 14 22' + circle(4.5, 5, 2.5),
)
export const Crosshair = glyph(compass + circle(12, 12, 7) + circle(12, 12, 1.5))
export const LocateFixed = glyph(compass + circle(12, 12, 8) + 'M12 9 15 12 12 15 9 12Z')
export const Scan = glyph(corners + 'M5 12H19')
export const Focus = glyph(corners + 'M12 7 17 12 12 17 7 12Z')
export const MousePointer2 = glyph('M3 3 21 11 14 14 11 21Z')
export const Eye = glyph(lens + circle(12, 12, 3.5))
export const EyeOff = glyph('M3 3 21 21M8 6Q15 1 22 12L19 16M16 18Q9 23 2 12L5 8M10 10Q8 15 14 14')
export const Globe2 = glyph(circle(12, 12, 9.5) + 'M2.5 12H21.5M12 2.5Q3 12 12 21.5Q21 12 12 2.5')
export const Target = glyph(circle(12, 12, 9.5) + circle(12, 12, 5.5) + circle(12, 12, 1))
export const Check = glyph('M3.5 12 9.5 18 20.5 6.5')
export const X = glyph('M5.5 5.5 18.5 18.5M5.5 18.5 18.5 5.5')
export const Plus = glyph('M4 12H20M12 4V20')
export const Minus = glyph('M4 12H20')
export const Play = glyph('M6 3.5 20 12 6 20.5Z')
export const Pause = glyph('M5 4H9V20H5ZM15 4H19V20H15Z')
export const StepForward = glyph('M4 5 15 12 4 19ZM19 4V20')
export const Clock3 = glyph(circle(12, 12, 9.5) + 'M12 6V12L17 14')
export const ArrowRight = glyph('M3 12H21M14 5 21 12 14 19')
export const ArrowLeft = glyph('M3 12H21M10 5 3 12 10 19')
export const ArrowUpRight = glyph('M5 19 19 5 M7 5H19V17')
export const ChevronRight = glyph('M9 5 16 12 9 19')
export const ChevronDown = glyph('M5 9 12 16 19 9')
export const CornerDownRight = glyph('M4 4V12L7 15H21M15 9 21 15 15 21')
export const RotateCw = glyph('M21 4V10H15 M20 10A8.5 8.5 0 1 0 19 17')
export const RotateCcw = glyph('M3 4V10H9 M4 10A8.5 8.5 0 1 1 5 17')
export const Menu = glyph('M3 5H21M3 12H17M3 19H21')
export const Power = glyph('M12 2V12M7 5A9 9 0 1 0 17 5')
export const LogOut = glyph('M11 3H5L3 5V19L5 21H11M9 12H22M17 7 22 12 17 17')
export const CircleHelp = glyph(circle(12, 12, 9.5) + 'M8.5 9A3.5 3.5 0 1 1 13 12.5L12 14M12 17V17.5')
export const AlertTriangle = glyph('M12 2.5 22 20H2ZM12 9V13M12 16V16.5')
export const Save = glyph('M3 3H17L21 7V21H3ZM7 3V9H16V3M7 21V14H17V21M13 6V7')
export const Bookmark = glyph('M5 5 7 3H17L19 5V22L12 17 5 22Z')
export const BookOpen = glyph('M12 6Q7 2 2 4V19Q7 17 12 21Q17 17 22 19V4Q17 2 12 6V21M5 8 9 9M15 9 19 8')
export const ScrollText = glyph(
  'M5 3H18Q22 3 22 9H17M17 8V17Q17 22 13 21H5Q2 21 2 16H12Q12 21 14 21M5 16V6Q5 3 8 3M8 7H13M8 11H12',
)
export const ListTree = glyph('M3 4V19H8M3 12H8M3 5H8M12 5H21M12 12H18M12 19H21')
export const ClipboardCheck = glyph('M8 5H4V21H20V5H16M8 3H16V7H8ZM8 13 11 16 16 11')
export const Copy = glyph('M8 8H21V21H8ZM4 16H3V3H16V4')
export const Download = glyph('M12 2V15M6 10 12 16 18 10M3 16V20L5 22H19L21 20V16')
export const Signal = glyph('M3 19V17M9 19V13M15 19V8M21 19V3')
export const Wifi = glyph(radio)
export const WifiOff = glyph('M3 3 21 21M2 8 4 6M9 5Q16 3 22 8M6 12 8 10M15 10 18 12M9 16 12 14M12 19V20')
export const Users = glyph(
  circle(9, 7, 4) + 'M2 21V18Q3 13 9 13Q15 13 16 18V21ZM16 4A4 4 0 0 1 16 11M18 14Q22 15 22 20',
)
export const Network = glyph('M9 2H15V8H9ZM2 16H8V22H2ZM16 16H22V22H16ZM12 8V12M5 16V12H19V16')
export const Settings2 = glyph('M2 7H6M12 7H22M2 17H13M19 17H22' + circle(9, 7, 3) + circle(16, 17, 3))
export const SlidersHorizontal = glyph(
  'M2 6H9M13 6H22M2 12H14M18 12H22M2 18H6M10 18H22' + circle(11, 6, 2) + circle(16, 12, 2) + circle(8, 18, 2),
)
export const HardDrive = glyph('M2 14 6 5H18L22 14V20H2ZM2 14H22M6 17H9M18 17H18.5')
export const Database = glyph('M3 6C3 1 21 1 21 6S3 11 3 6V18C3 23 21 23 21 18V6M3 12C3 17 21 17 21 12')
export const FolderClock = glyph('M10 19H2V4H9L12 7H21V10' + circle(16, 16, 6) + 'M16 13V16H19')
export const Code2 = glyph('M7 6 2 12 7 18M17 6 22 12 17 18M14 3 10 21')
export const Gamepad2 = glyph(
  'M8 6H16Q20 6 21 12L22 18Q21 22 16 16H8Q3 22 2 18L3 12Q4 6 8 6ZM6 11H10M8 9V13M15 12 15.5 12M18 10H18.5',
)
export const FlaskConical = glyph('M8 2H16M10 2V9L3 20 4 22H20L21 20 14 9V2M7 14H17M11 17H12')
export const Truck = glyph(
  'M2 17V5H14V17H9M14 9H18L22 13V17H21M3 17H4M14 17H16' + circle(6.5, 17.5, 2.5) + circle(18, 17.5, 2.5),
)
export const Factory = glyph('M2 20V5H6L7 13 13 9V13L21 9V20ZM6 16H7M11 16H12M16 16H17M3 2H5')
export const CircuitBoard = glyph(
  'M5 3H19L21 5V19L19 21H5L3 19V5ZM8 3V10L12 14V21M21 9H16V12M3 16H7' + circle(16, 14, 2),
)
export const Anvil = glyph('M2 5H22V9L18 12H15L14 16 19 19V21H5V19L10 16 9 12H7L2 8ZM9 12H15M2 8H11')
export const ShieldCheck = glyph(shield + 'M8 12 11 15 16 9')
export const Wrench = glyph('M21 5 17 9 14 6 18 2Q10 1 10 10L2 18 6 22 14 14Q23 14 21 5ZM6 18 7 17')
