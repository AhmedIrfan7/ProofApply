import type { Metadata } from "next";

export const metadata: Metadata = { title: "Privacy - ProofApply" };

export default function Privacy() {
  return (
    <main>
      <header>
        <a href="/" className="brand">
          ProofApply
        </a>
        <p>Job applications you can defend in an interview.</p>
      </header>
      <h1>What happens with your data</h1>
      <p>
        This is about the website where you sign in with GitHub. If you run ProofApply on your own
        computer, your work stays there, except for what you send to an AI service you chose.
      </p>

      <h2>What we save</h2>
      <ul>
        <li>
          From GitHub: your username, your name, your verified email addresses and the list of your
          public projects. We give the access back as soon as you are signed in.
        </li>
        <li>
          Your applications: the job post, the details you enter, the claims, and the lines of code
          behind them. We do not keep copies of your projects.
        </li>
        <li>
          How many free applications you used, and how much you used today. Both are saved next to a
          scrambled form of your GitHub ID.
        </li>
        <li>What our web searches about a company found, for 30 days, without who asked.</li>
        <li>
          One cookie that keeps you signed in for 7 days, and one for 10 minutes during the
          sign-in. There is no tracking and no advertising.
        </li>
      </ul>

      <h2>Who else sees it</h2>
      <ul>
        <li>
          AI services read the job post, your screenshots of it, and parts of your code. We remove
          passwords and keys that we recognise first. If you use your own API key, only the service
          you choose reads them.
        </li>
        <li>
          A search service gets the name of the company and words from the job post, never your
          details.
        </li>
        <li>The companies that run our server and our database store the data for us.</li>
      </ul>
      <p>We do not sell your data and do not train AI models with it.</p>

      <h2>Your own API key</h2>
      <p>
        It stays in the open page and is sent with each step. We never save it or write it to a
        log. Closing the page forgets it.
      </p>

      <h2>Delete everything</h2>
      <p>
        Open &ldquo;Sign out or delete&rdquo; when you are signed in. Your account and all
        applications are deleted at once. We only keep the two numbers next to the scrambled ID, so
        that nobody can start again with 3 more. The one for today goes away on a later day. Backups of the database can hold
        deleted data for a few more days.
      </p>
    </main>
  );
}
