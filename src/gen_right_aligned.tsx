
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

const logoBuf = readFileSync(path.join(ROOT, 'src/brand-assets/wordmark.png'))
const logoUri = `data:image/png;base64,${logoBuf.toString('base64')}`

// --- Right-Aligned Template 1: Chicago Showroom ---
function ShowroomRightAligned({ wordmarkStyle }: { wordmarkStyle: 'lowercase' | 'uppercase' | 'logo' }) {
  return (
    <div
      style={{
        width: 1080,
        height: 1920,
        backgroundColor: '#ECECEC',
        color: '#1A1A1A',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'flex-end',
        justifyContent: 'space-between',
        fontFamily: 'Inter',
        paddingTop: 320,
        paddingBottom: 220,
        paddingLeft: 120,
        paddingRight: 120,
      }}
    >
      {/* Header (Right-Aligned) */}
      <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end' }}>
        {wordmarkStyle === 'logo' ? (
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end' }}>
            <img src={logoUri} style={{ width: 120, height: 120, marginBottom: 12 }} />
            <span style={{ fontSize: 26, fontWeight: 700, letterSpacing: 3, textTransform: 'uppercase', color: '#111111' }}>
              PAST STUDIES
            </span>
          </div>
        ) : wordmarkStyle === 'uppercase' ? (
          <span style={{ fontSize: 36, fontWeight: 700, letterSpacing: 4, textTransform: 'uppercase', color: '#111111' }}>
            PAST STUDIES
          </span>
        ) : (
          <span style={{ fontSize: 44, fontWeight: 700, letterSpacing: -0.5, color: '#111111' }}>
            past studies
          </span>
        )}
      </div>

      {/* Main Copy (Right-Aligned) */}
      <div
        style={{
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'flex-end',
          textAlign: 'right',
          maxWidth: 820,
        }}
      >
        <span style={{ fontSize: 36, fontWeight: 600, lineHeight: 1.35, color: '#111111', marginBottom: 28 }}>
          New drops available in-person at our Chicago Showroom
        </span>

        <span style={{ fontSize: 30, fontWeight: 500, lineHeight: 1.4, color: '#333333', marginBottom: 24 }}>
          Book a studio appointment for Wednesday – Friday
        </span>

        <span style={{ fontSize: 28, fontWeight: 400, lineHeight: 1.4, color: '#666666' }}>
          Open hours Saturday & Sunday 12 – 4 PM
        </span>
      </div>

      {/* Empty Spacer (Replacing Star) */}
      <div style={{ height: 20 }} />
    </div>
  )
}

// --- Right-Aligned Template 2: Online Webdrops ---
function WebdropRightAligned({ wordmarkStyle }: { wordmarkStyle: 'lowercase' | 'uppercase' | 'logo' }) {
  return (
    <div
      style={{
        width: 1080,
        height: 1920,
        backgroundColor: '#ECECEC',
        color: '#1A1A1A',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'flex-end',
        justifyContent: 'space-between',
        fontFamily: 'Inter',
        paddingTop: 320,
        paddingBottom: 220,
        paddingLeft: 120,
        paddingRight: 120,
      }}
    >
      {/* Header (Right-Aligned) */}
      <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end' }}>
        {wordmarkStyle === 'logo' ? (
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end' }}>
            <img src={logoUri} style={{ width: 120, height: 120, marginBottom: 12 }} />
            <span style={{ fontSize: 26, fontWeight: 700, letterSpacing: 3, textTransform: 'uppercase', color: '#111111' }}>
              PAST STUDIES
            </span>
          </div>
        ) : wordmarkStyle === 'uppercase' ? (
          <span style={{ fontSize: 36, fontWeight: 700, letterSpacing: 4, textTransform: 'uppercase', color: '#111111' }}>
            PAST STUDIES
          </span>
        ) : (
          <span style={{ fontSize: 44, fontWeight: 700, letterSpacing: -0.5, color: '#111111' }}>
            past studies
          </span>
        )}
      </div>

      {/* Main Copy & Button (Right-Aligned) */}
      <div
        style={{
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'flex-end',
          textAlign: 'right',
          maxWidth: 820,
        }}
      >
        <span style={{ fontSize: 36, fontWeight: 600, lineHeight: 1.35, color: '#111111', marginBottom: 20 }}>
          All items are currently available for purchase through our website
        </span>

        <span style={{ fontSize: 30, fontWeight: 400, color: '#444444', marginBottom: 44 }}>
          www.paststudies.shop
        </span>

        {/* Link Sticker Button (Right-Aligned, NO link icon, NO arrow) */}
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            backgroundColor: '#111111',
            color: '#FFFFFF',
            paddingTop: 18,
            paddingBottom: 18,
            paddingLeft: 44,
            paddingRight: 44,
            borderRadius: 30,
            fontSize: 28,
            fontWeight: 600,
            letterSpacing: 0.3,
          }}
        >
          <span>Shop new drop</span>
        </div>
      </div>

      {/* Empty Spacer (Replacing Star) */}
      <div style={{ height: 20 }} />
    </div>
  )
}

async function run() {
  // Render lowercase wordmark versions (feltshowroom exact style)
  const svg1 = await satori(<ShowroomRightAligned wordmarkStyle="lowercase" />, { width: 1080, height: 1920, fonts })
  const png1 = new Resvg(svg1, { fitTo: { mode: 'width', value: 1080 } }).render().asPng()
  writeFileSync('/tmp/ig_templates/showroom_right_aligned.png', png1)

  const svg2 = await satori(<WebdropRightAligned wordmarkStyle="lowercase" />, { width: 1080, height: 1920, fonts })
  const png2 = new Resvg(svg2, { fitTo: { mode: 'width', value: 1080 } }).render().asPng()
  writeFileSync('/tmp/ig_templates/webdrop_right_aligned.png', png2)

  // Render logo mark versions
  const svg3 = await satori(<ShowroomRightAligned wordmarkStyle="logo" />, { width: 1080, height: 1920, fonts })
  const png3 = new Resvg(svg3, { fitTo: { mode: 'width', value: 1080 } }).render().asPng()
  writeFileSync('/tmp/ig_templates/showroom_right_aligned_logo.png', png3)

  const svg4 = await satori(<WebdropRightAligned wordmarkStyle="logo" />, { width: 1080, height: 1920, fonts })
  const png4 = new Resvg(svg4, { fitTo: { mode: 'width', value: 1080 } }).render().asPng()
  writeFileSync('/tmp/ig_templates/webdrop_right_aligned_logo.png', png4)

  console.log('Successfully generated right-aligned templates!')
}

run().catch(console.error)
