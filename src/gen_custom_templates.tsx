
import { readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import satori from 'satori'
import { Resvg } from '@resvg/resvg-js'
import React from 'react'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(__dirname, '..')

const RHT_DIR = path.join(ROOT, 'node_modules/@fontsource/red-hat-text/files')
const fonts = [
  { name: 'Red Hat Text', data: readFileSync(path.join(RHT_DIR, 'red-hat-text-latin-400-normal.woff')), weight: 400 as const, style: 'normal' as const },
  { name: 'Red Hat Text', data: readFileSync(path.join(RHT_DIR, 'red-hat-text-latin-500-normal.woff')), weight: 500 as const, style: 'normal' as const },
  { name: 'Red Hat Text', data: readFileSync(path.join(RHT_DIR, 'red-hat-text-latin-700-normal.woff')), weight: 700 as const, style: 'normal' as const },
]

const logoBuf = readFileSync(path.join(ROOT, 'src/brand-assets/wordmark.png'))
const logoUri = `data:image/png;base64,${logoBuf.toString('base64')}`

// --- VARIANT 1: feltshowroom-exact (Lowercase text wordmark 'past studies') ---

function ShowroomStoryV1() {
  return (
    <div
      style={{
        width: 1080,
        height: 1920,
        backgroundColor: '#ECECEC',
        color: '#1A1A1A',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'space-between',
        fontFamily: 'Red Hat Text',
        paddingTop: 320,
        paddingBottom: 220,
        paddingLeft: 130,
        paddingRight: 130,
      }}
    >
      {/* Header Wordmark */}
      <span style={{ fontSize: 48, fontWeight: 700, letterSpacing: -0.5, color: '#111111' }}>
        past studies
      </span>

      {/* Main Body Text */}
      <div
        style={{
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          textAlign: 'center',
          maxWidth: 820,
        }}
      >
        <span style={{ fontSize: 34, fontWeight: 500, lineHeight: 1.4, color: '#1A1A1A', marginBottom: 28 }}>
          New drops available in-person at our Chicago Showroom {'->'} link here to book a studio appointment for Wed–Fri
        </span>

        <span style={{ fontSize: 28, fontWeight: 400, lineHeight: 1.4, color: '#555555' }}>
          Otherwise open hours Sat & Sun 12–4PM
        </span>
      </div>

      {/* Bottom Star Accent */}
      <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center' }}>
        <svg width="28" height="28" viewBox="0 0 24 24" fill="#1A1A1A">
          <path d="M12 2l2.8 6.6 7.2.6-5.4 4.8 1.6 7-6.2-3.7-6.2 3.7 1.6-7-5.4-4.8 7.2-.6z"/>
        </svg>
      </div>
    </div>
  )
}

function WebdropStoryV1() {
  return (
    <div
      style={{
        width: 1080,
        height: 1920,
        backgroundColor: '#ECECEC',
        color: '#1A1A1A',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'space-between',
        fontFamily: 'Red Hat Text',
        paddingTop: 320,
        paddingBottom: 220,
        paddingLeft: 130,
        paddingRight: 130,
      }}
    >
      {/* Header Wordmark */}
      <span style={{ fontSize: 48, fontWeight: 700, letterSpacing: -0.5, color: '#111111' }}>
        past studies
      </span>

      {/* Main Body Text & Button */}
      <div
        style={{
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          textAlign: 'center',
          maxWidth: 820,
        }}
      >
        <span style={{ fontSize: 34, fontWeight: 500, lineHeight: 1.45, color: '#1A1A1A', marginBottom: 48 }}>
          All of the following items are currently available for purchase through our website {'->'} www.paststudies.shop
        </span>

        {/* Link Sticker Button (NO link icon) */}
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

      {/* Bottom Star Accent */}
      <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center' }}>
        <svg width="28" height="28" viewBox="0 0 24 24" fill="#1A1A1A">
          <path d="M12 2l2.8 6.6 7.2.6-5.4 4.8 1.6 7-6.2-3.7-6.2 3.7 1.6-7-5.4-4.8 7.2-.6z"/>
        </svg>
      </div>
    </div>
  )
}

// --- VARIANT 2: Monogram Logo + Uppercase Brand Name ---

function ShowroomStoryV2() {
  return (
    <div
      style={{
        width: 1080,
        height: 1920,
        backgroundColor: '#F2F1EF',
        color: '#1A1A1A',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'space-between',
        fontFamily: 'Red Hat Text',
        paddingTop: 280,
        paddingBottom: 220,
        paddingLeft: 130,
        paddingRight: 130,
      }}
    >
      {/* Monogram Logo + Uppercase */}
      <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center' }}>
        <img src={logoUri} style={{ width: 130, height: 130, marginBottom: 16 }} />
        <span style={{ fontSize: 28, fontWeight: 700, letterSpacing: 4, textTransform: 'uppercase', color: '#111111' }}>
          PAST STUDIES
        </span>
      </div>

      {/* Main Body Text */}
      <div
        style={{
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          textAlign: 'center',
          maxWidth: 820,
        }}
      >
        <span style={{ fontSize: 34, fontWeight: 500, lineHeight: 1.4, color: '#1A1A1A', marginBottom: 28 }}>
          New drops available in-person at our Chicago Showroom {'->'} link here to book a studio appointment for Wed–Fri
        </span>

        <span style={{ fontSize: 28, fontWeight: 400, lineHeight: 1.4, color: '#555555' }}>
          Otherwise open hours Sat & Sun 12–4PM
        </span>
      </div>

      {/* Bottom Star Accent */}
      <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center' }}>
        <svg width="28" height="28" viewBox="0 0 24 24" fill="#1A1A1A">
          <path d="M12 2l2.8 6.6 7.2.6-5.4 4.8 1.6 7-6.2-3.7-6.2 3.7 1.6-7-5.4-4.8 7.2-.6z"/>
        </svg>
      </div>
    </div>
  )
}

function WebdropStoryV2() {
  return (
    <div
      style={{
        width: 1080,
        height: 1920,
        backgroundColor: '#F2F1EF',
        color: '#1A1A1A',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'space-between',
        fontFamily: 'Red Hat Text',
        paddingTop: 280,
        paddingBottom: 220,
        paddingLeft: 130,
        paddingRight: 130,
      }}
    >
      {/* Monogram Logo + Uppercase */}
      <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center' }}>
        <img src={logoUri} style={{ width: 130, height: 130, marginBottom: 16 }} />
        <span style={{ fontSize: 28, fontWeight: 700, letterSpacing: 4, textTransform: 'uppercase', color: '#111111' }}>
          PAST STUDIES
        </span>
      </div>

      {/* Main Body Text & Button */}
      <div
        style={{
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          textAlign: 'center',
          maxWidth: 820,
        }}
      >
        <span style={{ fontSize: 34, fontWeight: 500, lineHeight: 1.45, color: '#1A1A1A', marginBottom: 48 }}>
          All of the following items are currently available for purchase through our website {'->'} www.paststudies.shop
        </span>

        {/* Link Sticker Button (NO link icon) */}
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

      {/* Bottom Star Accent */}
      <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center' }}>
        <svg width="28" height="28" viewBox="0 0 24 24" fill="#1A1A1A">
          <path d="M12 2l2.8 6.6 7.2.6-5.4 4.8 1.6 7-6.2-3.7-6.2 3.7 1.6-7-5.4-4.8 7.2-.6z"/>
        </svg>
      </div>
    </div>
  )
}

async function run() {
  // V1
  const svg1 = await satori(<ShowroomStoryV1 />, { width: 1080, height: 1920, fonts })
  const png1 = new Resvg(svg1, { fitTo: { mode: 'width', value: 1080 } }).render().asPng()
  writeFileSync('/tmp/ig_templates/past_studies_showroom_story_v1.png', png1)

  const svg2 = await satori(<WebdropStoryV1 />, { width: 1080, height: 1920, fonts })
  const png2 = new Resvg(svg2, { fitTo: { mode: 'width', value: 1080 } }).render().asPng()
  writeFileSync('/tmp/ig_templates/past_studies_webdrop_story_v1.png', png2)

  // V2
  const svg3 = await satori(<ShowroomStoryV2 />, { width: 1080, height: 1920, fonts })
  const png3 = new Resvg(svg3, { fitTo: { mode: 'width', value: 1080 } }).render().asPng()
  writeFileSync('/tmp/ig_templates/past_studies_showroom_story_v2.png', png3)

  const svg4 = await satori(<WebdropStoryV2 />, { width: 1080, height: 1920, fonts })
  const png4 = new Resvg(svg4, { fitTo: { mode: 'width', value: 1080 } }).render().asPng()
  writeFileSync('/tmp/ig_templates/past_studies_webdrop_story_v2.png', png4)

  console.log('Successfully generated all 4 story templates!')
}

run().catch(console.error)
