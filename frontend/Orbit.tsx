import type { CSSProperties } from "react";
import {
  FileText,
  FileImage,
  FileJson,
  Sheet,
  Table2,
  Image,
  ScanLine,
  LockKeyhole,
  FileCheck2,
} from "lucide-react";

const formats = [
  ["PDF", FileText],
  ["JPG", FileImage],
  ["PNG", Image],
  ["CSV", Table2],
  ["JSON", FileJson],
  ["XLSX", Sheet],
] as const;

export function Orbit() {
  return (
    <div className="orbit" aria-hidden="true">
      <svg viewBox="0 0 540 340" fill="none">
        <defs>
          <radialGradient id="ocean" cx=".29" cy=".23" r=".82">
            <stop stopColor="#45c8bb" />
            <stop offset=".52" stopColor="#10747e" />
            <stop offset=".89" stopColor="#112940" />
            <stop offset="1" stopColor="#296e80" />
          </radialGradient>
          <linearGradient id="tide">
            <stop stopColor="#51f6cd" stopOpacity="0" />
            <stop offset=".54" stopColor="#83ffe3" />
            <stop offset="1" stopColor="#51dbff" stopOpacity="0" />
          </linearGradient>
        </defs>
        <g stroke="url(#tide)" className="waves">
          {Array.from({ length: 14 }, (_, i) => (
            <path
              key={i}
              opacity=".24"
              d={`M-130 ${258 + i * 5} Q40 ${55 + i * 13} 270 200 T670 ${100 + i * 10}`}
            />
          ))}
        </g>
        <path
          className="comet"
          d="M356 60l104 -44"
          stroke="url(#tide)"
          strokeWidth="2"
        />
        <g transform="translate(270 167) rotate(-18)">
          <ellipse rx="234" ry="77" stroke="#9bf6f8" opacity=".48" />
          <g className="planet">
            <circle r="139" fill="url(#ocean)" stroke="#a5ffed" />
            <g stroke="#a8ffed" strokeWidth=".85" opacity=".45">
              {Array.from({ length: 17 }, (_, i) => {
                const y = (i - 8) * 15;
                const x = Math.sqrt(139 ** 2 - y ** 2);
                return (
                  <path
                    key={y}
                    d={`M${-x} ${y} Q0 ${y + x * 0.25} ${x} ${y}`}
                  />
                );
              })}
              <g className="meridians">
                {Array.from({ length: 23 }, (_, i) => (
                  <path
                    key={i}
                    d="M0 -139a139 139 0 0 1 0 278"
                    style={
                      { "--longitude": (i - 10) * 9 + "deg" } as CSSProperties
                    }
                  />
                ))}
              </g>
            </g>
          </g>
          <path
            d="M-234 0a234 77 0 0 0 468 0"
            stroke="#a2fff0"
            strokeWidth="1.4"
          />
          <circle cx="170" cy="53" r="4" fill="#cbfff6" />
        </g>
        <g className="satellites" color="#9effe7">
          {[LockKeyhole, FileCheck2].map((Icon, i) => (
            <g
              key={i}
              transform={i ? "translate(473 92)" : "translate(82 281)"}
            >
              <circle r="22" fill="#112d41" stroke="#54989c" />
              <Icon x="-11" y="-11" size={22} />
            </g>
          ))}
        </g>
        <g className="scan-card">
          <rect x="44" y="71" width="189" height="78" rx="12" fill="#f6fffe" />
          <ScanLine x="60" y="85" size={18} color="#10796f" />
          <text x="85" y="99" fill="#335362" fontSize="15" fontWeight="600">
            Printed total
          </text>
          <text x="60" y="132" fill="#102737" fontSize="25" fontWeight="700">
            ₹1,131.00
          </text>
        </g>
        <g className="delta-card">
          <rect
            x="302"
            y="201"
            width="201"
            height="77"
            rx="12"
            fill="#102437"
            stroke="#639496"
          />
          <text x="320" y="229" fill="#c7e5e6" fontSize="15">
            Sample difference
          </text>
          <text x="320" y="261" fill="#ffce98" fontWeight="700" fontSize="24">
            +₹10.00
          </text>
          <path
            d="M438 254h44m-44 -9h33"
            stroke="#ffce98"
            strokeWidth="4"
            strokeLinecap="round"
          />
        </g>
      </svg>
      <div className="formats">
        {formats.map(([name, Icon]) => (
          <span key={name}>
            <Icon size={17} />
            {name}
          </span>
        ))}
      </div>
    </div>
  );
}
