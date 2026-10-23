
import { readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import satori from 'satori'
import { Resvg } from '@resvg/resvg-js'
import React from 'react'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(__dirname, '..')

const INTER_DIR = path.join(ROOT, 'node_modules/@fontsource/inter/files')
const fonts = [
  { name: 'Inter', data: readFileSync(path.join(INTER_DIR, 'inter-latin-400-normal.woff')), weight: 400 as const, style: 'normal' as const },
  { name: 'Inter', data: readFileSync(path.join(INTER_DIR, 'inter-latin-500-normal.woff')), weight: 500 as const, style: 'normal' as const },
  { name: 'Inter', data: readFileSync(path.join(INTER_DIR, 'inter-latin-600-normal.woff')), weight: 600 as const, style: 'normal' as const },
  { name: 'Inter', data: readFileSync(path.join(INTER_DIR, 'inter-latin-700-normal.woff')), weight: 700 as const, style: 'normal' as const },
]

// --- High-End Designer Layout 1: Showroom Drop ---
function HighEndShowroom({ copyVariant }: { copyVariant: 1 | 2 }) {
  return (
    <div
      style={{
        width: 1080,
        height: 1920,
        backgroundColor: '#EBEBEB',
        color: '#111111',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'flex-start',
        justifyContent: 'space-between',
        fontFamily: 'Inter',
        paddingTop: 300,
        paddingBottom: 260,
        paddingLeft: 110,
        paddingRight: 110,
      }}
    >
      {/* Header Wordmark */}
      <span
        style={{
          fontSize: 52,
          fontWeight: 700,
          letterSpacing: '-1.8px',
          color: '#111111',
          lineHeight: 1.0,
        }}
      >
        past studies
      </span>

      {/* Main Editorial Block */}
      <div
        style={{
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'flex-start',
          textAlign: 'left',
          maxWidth: 820,
        }}
      >
        <span
          style={{
            fontSize: 40,
            fontWeight: 600,
            lineHeight: 1.25,
            letterSpacing: '-1.2px',
            color: '#111111',
            marginBottom: 36,
          }}
        >
          New drop available in-person at our Chicago Showroom.
        </span>

        {copyVariant === 1 ? (
          <>
            <div
              style={{
                display: 'flex',
                flexDirection: 'column',
                fontSize: 30,
                fontWeight: 500,
                lineHeight: 1.4,
                letterSpacing: '-0.6px',
                color: '#333333',
                marginBottom: 32,
              }}
            >
              <span>Wednesday – Friday: By appointment</span>
              <span>Saturday & Sunday: Open hours 12 – 4 PM</span>
            </div>

            <span
              style={{
                fontSize: 28,
                fontWeight: 500,
                lineHeight: 1.3,
                letterSpacing: '-0.5px',
                color: '#666666',
              }}
            >
              Link here to book a studio appointment
            </span>
          </>
        ) : (
          <>
            <div
              style={{
                display: 'flex',
                flexDirection: 'column',
                fontSize: 32,
                fontWeight: 500,
                lineHeight: 1.4,
                letterSpacing: '-0.7px',
                color: '#222222',
                marginBottom: 28,
              }}
            >
              <span>Book a studio appointment for Wed – Fri</span>
              <span>Open hours Sat & Sun 12 – 4 PM</span>
            </div>

            <span
              style={{
                fontSize: 28,
                fontWeight: 400,
                lineHeight: 1.3,
                letterSpacing: '-0.5px',
                color: '#666666',
              }}
            >
              Link above to select your time slot
            </span>
          </>
        )}
      </div>

      {/* Empty bottom balance */}
      <div style={{ height: 10 }} />
    </div>
  )
}

// --- High-End Designer Layout 2: Webdrop ---
function HighEndWebdrop({ copyVariant }: { copyVariant: 1 | 2 }) {
  return (
    <div
      style={{
        width: 1080,
        height: 1920,
        backgroundColor: '#EBEBEB',
        color: '#111111',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'flex-start',
        justifyContent: 'space-between',
        fontFamily: 'Inter',
        paddingTop: 300,
        paddingBottom: 260,
        paddingLeft: 110,
        paddingRight: 110,
      }}
    >
      {/* Header Wordmark */}
      <span
        style={{
          fontSize: 52,
          fontWeight: 700,
          letterSpacing: '-1.8px',
          color: '#111111',
          lineHeight: 1.0,
        }}
      >
        past studies
      </span>

      {/* Main Editorial Block & Pill Button */}
      <div
        style={{
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'flex-start',
          textAlign: 'left',
          maxWidth: 820,
        }}
      >
        <span
          style={{
            fontSize: 40,
            fontWeight: 600,
            lineHeight: 1.25,
            letterSpacing: '-1.2px',
            color: '#111111',
            marginBottom: 20,
          }}
        >
          All items from our new drop are currently available for purchase online.
        </span>

        <span
          style={{
            fontSize: 32,
            fontWeight: 400,
            letterSpacing: '-0.8px',
            color: '#555555',
            marginBottom: 44,
          }}
        >
          www.paststudies.shop
        </span>

        {/* Link Sticker Button (Left-Aligned, NO icon) */}
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            backgroundColor: '#111111',
            color: '#FFFFFF',
            paddingTop: 20,
            paddingBottom: 20,
            paddingLeft: 46,
            paddingRight: 46,
            borderRadius: 36,
            fontSize: 28,
            fontWeight: 600,
            letterSpacing: '-0.4px',
          }}
        >
          <span>Shop new drop</span>
        </div>
      </div>

      {/* Empty bottom balance */}
      <div style={{ height: 10 }} />
    </div>
  )
}

async function run() {
  const svg1 = await satori(<HighEndShowroom copyVariant={1} />, { width: 1080, height: 1920, fonts })
  const png1 = new Resvg(svg1, { fitTo: { mode: 'width', value: 1080 } }).render().asPng()
  writeFileSync('/tmp/ig_templates/high_end_showroom_v1.png', png1)

  const svg2 = await satori(<HighEndShowroom copyVariant={2} />, { width: 1080, height: 1920, fonts })
  const png2 = new Resvg(svg2, { fitTo: { mode: 'width', value: 1080 } }).render().asPng()
  writeFileSync('/tmp/ig_templates/high_end_showroom_v2.png', png2)

  const svg3 = await satori(<HighEndWebdrop copyVariant={1} />, { width: 1080, height: 1920, fonts })
  const png3 = new Resvg(svg3, { fitTo: { mode: 'width', value: 1080 } }).render().asPng()
  writeFileSync('/tmp/ig_templates/high_end_webdrop_v1.png', png3)

  console.log('Generated high-end designer templates!')
}

run().catch(console.error)
