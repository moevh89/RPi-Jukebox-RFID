import React, { useState } from 'react';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import SetTimerDialog from './set-timer-dialog';

// react-i18next without initialization returns the translation keys
jest.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key) => key }),
}));

const Wrapper = ({ defaultWaitSeconds, setTimer = jest.fn() }) => {
  const [waitSeconds, setWaitSeconds] = useState(0);
  return (
    <SetTimerDialog
      type="shutdown"
      enabled={false}
      setTimer={setTimer}
      cancelTimer={jest.fn()}
      waitSeconds={waitSeconds}
      setWaitSeconds={setWaitSeconds}
      defaultWaitSeconds={defaultWaitSeconds}
    />
  );
};

const openDialog = async () => {
  await userEvent.click(screen.getByRole('button', { name: 'settings.timers.set' }));
  return screen.findByRole('button', { name: 'settings.timers.dialog.start' });
};

describe('SetTimerDialog', () => {
  it('offers the saved default and starts the timer with it', async () => {
    const setTimer = jest.fn();
    render(<Wrapper defaultWaitSeconds={1800} setTimer={setTimer} />);

    const start = await openDialog();
    expect(start).toBeEnabled();
    expect(screen.getByRole('slider')).toHaveAttribute('aria-valuenow', '30');

    await userEvent.click(start);
    expect(setTimer).toHaveBeenCalledWith(1800);
  });

  it('starts without a selection if there is no default', async () => {
    render(<Wrapper defaultWaitSeconds={0} />);
    expect(await openDialog()).toBeDisabled();
  });

  it('does not offer a default the slider cannot show', async () => {
    render(<Wrapper defaultWaitSeconds={1234} />);
    expect(await openDialog()).toBeDisabled();
  });
});
