import { memo, useId } from "react";

function RivetMark() {
  // The entry page has two responsive wordmarks. Each needs its own paint IDs.
  const id = useId();
  const paint = (name: string) => "url(#" + id + name + ")";
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 112 114"
      width="38"
      height="38"
      fill="none"
      className="rivet-mark"
    >
      <defs>
        <linearGradient
          id={id + "crown"}
          x1="6"
          y1="25"
          x2="102"
          y2="25"
          gradientUnits="userSpaceOnUse"
        >
          <stop stopColor="#09977f" />
          <stop offset=".53" stopColor="#5be5bd" />
          <stop offset="1" stopColor="#18b593" />
        </linearGradient>
        <linearGradient id={id + "fold"} x1="0" y1="0" x2="1" y2="1">
          <stop stopColor="#00493e" />
          <stop offset=".58" stopColor="#008470" />
          <stop offset="1" stopColor="#0bb294" />
        </linearGradient>
        <linearGradient
          id={id + "band"}
          x1="6"
          y1="48"
          x2="106"
          y2="64"
          gradientUnits="userSpaceOnUse"
        >
          <stop stopColor="#006656" />
          <stop offset=".32" stopColor="#00967c" />
          <stop offset=".74" stopColor="#19c5a0" />
          <stop offset="1" stopColor="#72e9c6" />
        </linearGradient>
        <linearGradient
          id={id + "base"}
          x1="8"
          y1="85"
          x2="106"
          y2="92"
          gradientUnits="userSpaceOnUse"
        >
          <stop stopColor="#49dcb5" />
          <stop offset=".52" stopColor="#069e81" />
          <stop offset="1" stopColor="#006050" />
        </linearGradient>
        <radialGradient id={id + "brass"} cx=".32" cy=".22" r=".82">
          <stop stopColor="#fffad8" />
          <stop offset=".48" stopColor="#ffd783" />
          <stop offset="1" stopColor="#ba702c" />
        </radialGradient>
      </defs>
      <path d="M30 34v11.5L56 35l25 11V34L56 23Z" fill={paint("fold")} />
      <path d="M80.75 34v12l25.25-11V24Z" fill="#006052" />
      <path d="M6 24 56 2l50 22-25 11-25-11-25 11Z" fill={paint("crown")} />
      <path d="M56 2v22l25 11 25-11Z" fill="#006451" opacity=".16" />
      <path d="m6 79 25-11 25 11 25-11 25 11-50 23Z" fill={paint("base")} />
      <path d="M6 79v11l50 22V100Z" fill="#007764" />
      <path d="M56 100v12l50-22V79Z" fill={paint("fold")} />
      <path
        d="M7 79l49 22 42-18.48"
        stroke="#9ff9dc"
        strokeOpacity=".72"
        strokeWidth="1.5"
      />
      <path d="M6 24 106 68v22L6 46Z" fill={paint("band")} />
      <path
        d="M6 25 106 69"
        stroke="#b3ffe5"
        strokeOpacity=".65"
        strokeWidth="1.8"
      />
      <circle cx="56" cy="57" r="9.9" fill="#004c42" />
      <path
        d="M47 60a9.5 9.5 0 0 0 18 0"
        stroke="#9cf3cf"
        strokeOpacity=".55"
        strokeWidth="1"
      />
      <circle cx="56" cy="56.6" r="7.4" fill={paint("brass")} />
      <path
        d="M50 55a6.4 6.4 0 0 1 8-4.5"
        stroke="#fff9dc"
        strokeWidth="1.2"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function Brand() {
  return (
    <strong className="brand">
      <RivetMark />
      SumRivet
    </strong>
  );
}

// Repeated linework keeps the engraving crisp at each viewport size.
export const BankEngraving = memo(function BankEngraving() {
  return (
    <svg
      className="engraving"
      viewBox="0 0 560 280"
      fill="none"
      stroke="currentColor"
      strokeWidth=".95"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <defs>
        <pattern
          id="hatch"
          width="3"
          height="3"
          patternUnits="userSpaceOnUse"
          patternTransform="rotate(32)"
        >
          <path d="M0 0V3" strokeWidth="1.65" />
        </pattern>
        <pattern
          id="masonry"
          width="48"
          height="22"
          patternUnits="userSpaceOnUse"
        >
          <path
            d="M0 0H48M0 11H48M8 0v11m24 0v11"
            opacity=".55"
            strokeWidth=".7"
          />
        </pattern>
        <pattern id="teeth" width="7" height="6" patternUnits="userSpaceOnUse">
          <path d="M1 0v5h3V0M5 0v5" />
        </pattern>
        <g id="column" fill="var(--stone)">
          <path d="M-10 165h20l4 121h-28z" />
          <path d="M5 165h5l4 121H7z" fill="url(#hatch)" />
          {[-8, -5, -2, 1, 4, 7].map((x) => (
            <path key={x} d={`M${x} 171l${x * 0.38} 115`} strokeWidth=".8" />
          ))}
          <path d="M-17 148h34v6l-4 3-2 8h-22l-2-8-4-3zM-18 147h36v4h-36zM-12 165h24v3h-24z" />
          <path d="M-17 152h34M-9 155h18m-16 3h14m-13 3h12M-12 169h24" />
          {[-12, 12].map((x) => (
            <g key={x}>
              <circle cx={x} cy="157" r="5" />
              <circle cx={x} cy="157" r="2.5" />
              <circle cx={x} cy="157" r="1" fill="currentColor" />
            </g>
          ))}
        </g>
        <g id="arch">
          <path d="M-14 288v-65a14 14 0 0 1 28 0v65" fill="url(#hatch)" />
          <path d="M-17 288v-65a17 17 0 0 1 34 0v65M-14 223h28m-14-14v79m-8-76 8 11 8-11M-9 223v65m18-65v65M-14 237h28m-28 15h28m-28 15h28" />
        </g>
        <g id="facade">
          <rect x="175" y="146" width="344" height="144" fill="var(--stone)" />
          <rect x="175" y="146" width="344" height="144" fill="url(#masonry)" />
          <path
            d="M175 147h344v33H175zM177 186h342v4H177z"
            fill="url(#hatch)"
          />
          {[0, 1, 2, 3, 4, 5, 6].map((i) => (
            <g key={i} transform={`translate(${203 + i * 48} 0)`}>
              <use href="#arch" />
              <path d="M-14 150h6l3 138h-8z" fill="url(#hatch)" />
            </g>
          ))}
          {[0, 1, 2, 3, 4, 5, 6, 7].map((i) => (
            <use key={i} href="#column" x={179 + i * 48} />
          ))}
          <path
            fill="var(--stone)"
            d="M150 103h394v7l-7 4v9l-6 3v16l3 6H160l3-6v-16l-6-3v-9l-7-4z"
          />
          <path d="M151 108h392m-388 4h384m-381 9h378m-375 4h372m-370 3h368m-368 12h368m-369 3h370m-371 3h372" />
          <path fill="url(#teeth)" d="M157 114h380v6H157z" />
          {Array.from({ length: 30 }, (_, i) => (
            <path key={i} d={`M${170 + i * 12} 130v8m2-8v8m2-8v8`} />
          ))}
        </g>
      </defs>
      <g strokeWidth=".65" opacity=".55">
        {Array.from({ length: 49 }, (_, i) => (
          <path
            key={i}
            d={`M${85 + Math.sin(i * 0.4) * 28} ${86 + i * 4}h480`}
          />
        ))}
      </g>
      <g fill="var(--stone)">
        <path d="M46 113h176c-9-5-20-6-30-6q-12-13-29-8-12-7-23 0c-8 7-28-1-43 9zM380 63h169q-12-6-30-5-9-8-20-6-13-15-30-2-11-2-20 6z" />
        <path d="M88 111h112m-77-4h60m259-47h78m-58-4h31" strokeWidth=".65" />
      </g>
      <path
        d="M146 64q7-2 12 4 3-7 10-8m16-17q4-2 9 3 2-5 7-6m6 30q6-1 9 3 3-6 8-6"
        strokeWidth="1.6"
      />
      <use href="#facade" transform="matrix(.49 -.14 0 1 457 74)" />
      <use href="#facade" transform="matrix(.46 -.16 0 1 -75 83)" />
      <use href="#facade" />
      <path d="M142 106 347 13l205 93z" fill="var(--stone)" strokeWidth="2" />
      <path d="M150 106 347 18l197 88M157 106l190-84 190 84M168 105l179-78 179 78" />
      <path d="m184 101 163-70 163 70z" fill="url(#hatch)" />
      <path d="m207 96 140-60 140 60z" fill="var(--stone)" />
      <path d="m214 95 133-56 133 56z" fill="url(#masonry)" />
      <g transform="translate(347 74)" fill="var(--stone)">
        {[-1, 1].map((side) => (
          <g key={side} transform={`scale(${side} 1)`}>
            <path d="M18 1q17-13 33-2T97 15q-23 6-46-4T18 13Z" />
            {Array.from({ length: 9 }, (_, i) => (
              <path
                key={i}
                d={`M${24 + i * 6} ${7 + i}q1-10 10-11 0 9-10 11z`}
              />
            ))}
          </g>
        ))}
        <circle r="22" />
        <circle r="19" />
        <circle r="16" fill="url(#hatch)" />
        <path d="M0-12 11-8v8Q10 8 0 13-10 8-11 0v-8Z" />
        <path d="m-6-1 4 5 8-9" strokeWidth="2.5" />
      </g>
    </svg>
  );
});
