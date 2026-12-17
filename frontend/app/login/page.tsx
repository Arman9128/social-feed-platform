import type { Metadata } from 'next';
import { AuthForm } from '@/components/AuthForm';

export const metadata: Metadata = { title: 'Вход' };
export default function LoginPage() { return (
    <div className="login">
      <div className="sky" aria-hidden />
      <p className="login-claim">Кадры от&nbsp;тех, за&nbsp;кем хочется следить</p>
      <AuthForm />
    </div>
  ); }
