import js from '@eslint/js';
import boundaries from 'eslint-plugin-boundaries';
import reactHooks from 'eslint-plugin-react-hooks';
import reactRefresh from 'eslint-plugin-react-refresh';
import globals from 'globals';
import tseslint from 'typescript-eslint';

export default tseslint.config(
  {
    ignores: ['dist', 'node_modules', 'coverage', 'src/core/api-types.ts'],
  },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  {
    files: ['**/*.{ts,tsx}'],
    languageOptions: {
      ecmaVersion: 2022,
      globals: {
        ...globals.browser,
      },
    },
    plugins: {
      'react-hooks': reactHooks,
      'react-refresh': reactRefresh,
      boundaries,
    },
    settings: {
      'boundaries/legacy-warnings': false,
      'boundaries/ignore': ['**/*.css'],
      'boundaries/elements': [
        { type: 'core', pattern: 'src/core/**' },
        { type: 'shared', pattern: 'src/shared/**' },
        { type: 'features', pattern: 'src/features/**' },
        { type: 'app', pattern: 'src/app/**' },
        { type: 'app', pattern: 'src/test/**' },
      ],
      'import/resolver': {
        typescript: {
          project: './tsconfig.json',
        },
      },
    },
    rules: {
      ...reactHooks.configs['recommended-latest'].rules,
      'react-refresh/only-export-components': ['error', { allowConstantExport: true }],
      'boundaries/element-types': [
        'error',
        {
          default: 'disallow',
          policies: [
            {
              from: { element: { type: 'core' } },
              allow: { to: { element: { types: ['core'] } } },
            },
            {
              from: { element: { type: 'shared' } },
              allow: { to: { element: { types: ['core', 'shared'] } } },
            },
            {
              from: { element: { type: 'features' } },
              allow: { to: { element: { types: ['core', 'shared', 'features'] } } },
            },
            {
              from: { element: { type: 'app' } },
              allow: { to: { element: { types: ['core', 'shared', 'features', 'app'] } } },
            },
          ],
        },
      ],
      'boundaries/no-unknown': 'error',
    },
  },
);
