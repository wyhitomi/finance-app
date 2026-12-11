import {
  type PublicKeyCredentialCreationOptionsJSON,
  type PublicKeyCredentialRequestOptionsJSON,
  browserSupportsWebAuthn,
  startAuthentication,
  startRegistration,
} from '@simplewebauthn/browser'

import { post } from '../api/client'

export const passkeysSupported = (): boolean => browserSupportsWebAuthn()

export async function loginWithPasskey(): Promise<void> {
  const optionsJSON = await post<PublicKeyCredentialRequestOptionsJSON>(
    '/api/auth/passkey/login/options',
  )
  const credential = await startAuthentication({ optionsJSON })
  await post('/api/auth/passkey/login/verify', { credential })
}

export async function registerPasskeyFromInvitation(
  token: string,
  displayName: string | null,
  passkeyName: string,
): Promise<void> {
  const path = `/api/auth/invitations/${encodeURIComponent(token)}/register`
  const optionsJSON = await post<PublicKeyCredentialCreationOptionsJSON>(`${path}/options`, {
    display_name: displayName,
  })
  const credential = await startRegistration({ optionsJSON })
  await post(`${path}/verify`, {
    credential,
    display_name: displayName,
    passkey_name: passkeyName,
  })
}

export async function loginWithTotp(email: string, code: string): Promise<void> {
  await post('/api/auth/totp/login', { email, code })
}

/** A friendly default name for the new passkey, e.g. "iPhone" or "Mac". */
export function guessDeviceName(userAgent = navigator.userAgent): string {
  if (/iPhone/.test(userAgent)) return 'iPhone'
  if (/iPad/.test(userAgent)) return 'iPad'
  if (/Android/.test(userAgent)) return 'Android'
  if (/Mac OS X/.test(userAgent)) return 'Mac'
  if (/Windows/.test(userAgent)) return 'Windows'
  return 'Passkey'
}
