/** Fonts loaded via @fontsource in main.tsx; Expo hooks are no-ops. */
export const Inter_400Regular = 'Inter';
export const Inter_500Medium = 'Inter';
export const Inter_600SemiBold = 'Inter';
export const Inter_700Bold = 'Inter';
export function useFonts(_map: Record<string, unknown>): [boolean, Error | null] {
  return [true, null];
}
