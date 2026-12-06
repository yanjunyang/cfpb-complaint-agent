# Layer 2 不确定项复核单

由脚本从 `layer2_labelling yj.md` 抽出所有带 `?` 和空着的格子，叙述全文取自 `pools/`。**不含任何模型给的建议标签**：每条读完后在「决定」后面写 R / N / D，以及一句理由（理由会成为 gold 的说明）。

复核规则（来自 criterion 本身）：criterion 写 "Relevant only if ... stated" 的，要靠推断或假设才成立的条件算**没写**。若你认为该算，就是 criterion 要改，在「criterion 要改吗」里写出来，而不是在这一条上破例。

## 各题现状（去掉不确定项后）

| pool | 题 | 类型 | min_citations | R | D | N | 不确定 |
|---|---|---|---|---|---|---|---|
| P04 | C-080 | locked_detail | 1 | 0 | 0 | 3 | 3 |
| P05 | C-081 = C-108 | locked_detail | 2 | 1 | 0 | 8 | 3 |
| P06 | C-082 | locked_detail | 1 | 1 | 0 | 4 | 1 |
| P08 | C-086 | locked_detail | 2 | 0 | 0 | 9 | 2 |
| P09 | C-087 | locked_detail | 2 | 2 | 0 | 8 | 2 |
| P11 | C-089 | locked_detail | 2 | 17 | 0 | 6 | 3 |
| P12 | C-090 | locked_detail | 2 | 2 | 0 | 31 | 3 |
| P13 | C-091 | summary | 2 | 0 | 0 | 2 | 4 |
| P14 | C-092 | summary | 3 | 0 | 0 | 1 | 14 |
| P15 | C-093 | sql_to_rag | None | 1 | 0 | 14 | 3 |
| P16 | C-093 | sql_to_rag | None | 4 | 3 | 7 | 3 |
| P17 | C-094 | sql_to_rag | None | 1 | 2 | 25 | 1 |
| P18 | C-095 = C-111 | sql_to_rag | None | 12 | 0 | 16 | 3 |
| P23 | C-101 | rag_to_sql | None | 34 | 0 | 3 | 1 |
| P27 | C-109 | parallel_compare | None | 1 | 1 | 4 | 1 |
| P28 | C-109 | parallel_compare | None | 0 | 0 | 4 | 1 |
| P31 | C-111 | parallel_compare | None | 6 | 3 | 15 | 1 |

# A. 决定 gold 的项（R 成不成立；内容题 / 复合题）（14 条）

## P04 · C-080（locked_detail，min_citations = 1）

**题目**：Among credit card complaints from Georgia received in April 2025 under the sub-issue 'Problem with balance transfer', did any consumer say a balance transfer showed as completed but the other creditor never received the money? Give an example.

**criterion**：Relevant only if both are stated: (1) the card issuer processed, sent or showed a balance transfer as completed, and (2) the creditor or account that was to be paid had not received the money when the complaint was written. Not relevant: a transfer that arrived late but did arrive; fees, rates or promotional terms of a transfer; a transfer that was refused or never started; moving money between the consumer's own deposit accounts; letters 'transferring liability' for an account.

### 1. 12980520 · GA · 20250414 · 原 sheet 第 117 行

- 你的标注：`R? Need discussion`
- 决定：n
- 理由：YJ 2026-12-06 复核：转到本人自己的账户（criterion 排除项）
- criterion 要改吗：

> ** The times stated below are Eastern Standard Time On [DATE] at [REDACTED] and [REDACTED] I made [REDACTED] transfers from my Chime Savings account to my Chime Credit Builder account to cover a payment of {$840.00} to [REDACTED]. ( a rent payment plan program ) {$840.00} at [REDACTED] and {$10.00} at [REDACTED]. I have [REDACTED] set up to process payments automatically. At [REDACTED] an automatic attempt was made to my [REDACTED] card but was declined ( reasonably so, because I made the full balance available at [REDACTED] ; the {$10.00} transfer ). After transferring my money I then proceeded to manually make my rent payment of {$840.00} in the [REDACTED] app at [REDACTED]. It was declined. Funds of {$850.00} was transferred in total and this payment should have been successful but it was not. I then checked my account through the Chime app and the money was taken with no transactions stating where the money had gone. I then called Chime at [REDACTED] to find out why my card was declined when the funds were available and why my transfer total of {$850.00} was no longer in any of my Chime accounts. The agent told me to wait [REDACTED] hours for it to post. After waiting, I called Chime back because [REDACTED] had not received my payment, leaving my rent unpaid for the month of [REDACTED] and the money in my account was no longer there with no form of proof of payment. I was then told to wait [REDACTED] hours. I called back the next morning at [REDACTED] inquiring where my money went because the merchant I intended to pay did not receive payment and my money was no longer in my account. After asking my name, last four of my social, the amount I transferred and the amount I paid to [REDACTED], I was told that the amount of {$840.00} was pending. I asked why I wasnt able to see it in my app, as this has never been a problem and was told that it would post soon. It never posted. Since then I have spoken to countless agents and have been given the run around because Chime has taken my money. I was told on a call on [DATE] at [REDACTED] that a ticket would be made to escalate the issue and that I would hear back in [REDACTED] hours. I never received follow up and when I called Chime back they informed me that the ticket never existed. I was also told by an agent that my account does not have a pending transaction of {$840.00} from [REDACTED] as a previous agent reassured me. There was even an agent who tried to tell me that I never transferred a total of {$850.00} from my Chime Savings to my Chime Credit Builder and when given timestamps I was hung up on. One agent escalated the issue via phone and I spoke to someone named [REDACTED] in which she said she would escalate the issue as well. She gave me a ticket that did not exist when I called to check the status of it. The {$850.00} that was once in my account is no longer there and Chime has no records of me making any posted transactions to make it make sense.

### 2. 13004720 · GA · 20250415 · 原 sheet 第 118 行

- 你的标注：`R/D? Need discussion`
- 决定：r
- 理由：
- criterion 要改吗：

> I am writing to formally file a complaint regarding a balance transfer transaction initiated in [DATE] between my USAA credit card and my [REDACTED] credit account. The transfer amount was {$3000.00}. While the transaction initially appeared as successful on my USAA account, the payment was never received by [REDACTED], resulting in a late fee and negative impact on my credit report.
>
> Upon discovering the issue, I immediately contacted [REDACTED] and was informed that no payment had been received. I then reached out to USAA, who confirmed that the transfer had been processed and stated they would contact [REDACTED] directly to resolve the matter. During this time, a credit was temporarily applied to my USAA account.
>
> The following month, the {$3000.00} transaction was still reflected on my USAA account, yet the payment remained unposted to [REDACTED]. As a result, my [REDACTED] account continued to show an outstanding balance, which negatively affected my credit score due to increased credit utilization. Additionally, I have accrued unnecessary interest and higher monthly payment obligations.
>
> Over the course of several months, I contacted [REDACTED] via both phone and chat for updates, but was repeatedly given vague or unhelpful responses. Nearly a year has passed, and the matter remains unresolved. Both USAA and [REDACTED] continue to refer me back to the other, while my funds remain unaccounted for.
>
> In [DATE], I received a message via chat from a [REDACTED] representative named [REDACTED], requesting an * Electronic Transmittal * and * Payee Inquiry Form *. When I contacted USAA to request these documents, I was informed that they could not provide them. I relayed this information to [REDACTED] and was later advised by another representative to submit a copy of the electronic transfer confirmation from my transaction history. With their guidance, I obtained the document and submitted it as instructed. However, [REDACTED] later informed me that the documentation was insufficient to process the payment.
>
> It was eventually discovered that the payment was sent to an incorrect account number due to a single-digit error in the last digitspecifically, a [REDACTED] instead of an [REDACTED]. I had used the automated system to initiate the transfer and carefully verified the account number input at the time. It is highly unlikely this was a verbal error on my part, and I believe the mistake may have been due to either system error or transcription oversight.
>
> Throughout this prolonged and distressing experience, I have made every effort to provide all requested documentation and cooperate with both institutions. In the midst of this situation, I also suffered the loss of my father, which has only added to the emotional toll. Each attempt to follow up has been met with frustration, lack of accountability, and repeated runarounds from both parties.
>
> At this point, I am out {$3000.00}, and neither [REDACTED] nor USAA has taken full responsibility or offered a clear path to resolution. I am requesting immediate action to recover the missing funds and correct the reporting on my credit profile.
>
> Please treat this matter with urgency. I am prepared to escalate this issue further, including filing complaints with the [REDACTED], and any other relevant oversight bodies if necessary.

### 3. 13045018 · GA · 20250417 · 原 sheet 第 119 行

- 你的标注：`R/D? Need discussion, content almost the same as 13004720`
- 你提到的 13004720 在这一列的标签：`R/D? Need discussion`
- 决定：r
- 理由：
- criterion 要改吗：

> I am writing to formally file a complaint regarding a balance transfer transaction initiated in [DATE] between my [REDACTED] credit card and my [REDACTED] credit account. The transfer amount was {$3000.00}. While the transaction initially appeared as successful on my [REDACTED] account, the payment was never received by [REDACTED], resulting in a late fee and negative impact on my credit report. Upon discovering the issue, I immediately contacted [REDACTED] and was informed that no payment had been received. I then reached out to [REDACTED], who confirmed that the transfer had been processed and stated they would contact [REDACTED] directly to resolve the matter. During this time, a credit was temporarily applied to my [REDACTED] account. The following month, the {$3000.00} transaction was still reflected on my [REDACTED] account, yet the payment remained unposted to [REDACTED]. As a result, my [REDACTED] account continued to show an outstanding balance, which negatively affected my credit score due to increased credit utilization. Additionally, I have accrued unnecessary interest and higher monthly payment obligations. Over the course of several months, I contacted [REDACTED] via both phone and chat for updates, but was repeatedly given vague or unhelpful responses. Nearly a year has passed, and the matter remains unresolved. Both [REDACTED] and [REDACTED] continue to refer me back to the other, while my funds remain unaccounted for. In [DATE], I received a message via chat from a [REDACTED] representative named [REDACTED], requesting an * Electronic Transmittal * and * Payee Inquiry Form *. When I contacted [REDACTED] to request these documents, I was informed that they could not provide them. I relayed this information to [REDACTED] and was later advised by another representative to submit a copy of the electronic transfer confirmation from my transaction history. With their guidance, I obtained the document and submitted it as instructed. However, [REDACTED] later informed me that the documentation was insufficient to process the payment. It was eventually discovered that the payment was sent to an incorrect account number due to a single-digit error in the last digitspecifically, a 2 instead of an 8. I had used the automated system to initiate the transfer and carefully verified the account number input at the time. It is highly unlikely this was a verbal error on my part, and I believe the mistake may have been due to either system error or transcription oversight. Throughout this prolonged and distressing experience, I have made every effort to provide all requested documentation and cooperate with both institutions. In the midst of this situation, I also suffered the loss of my father, which has only added to the emotional toll. Each attempt to follow up has been met with frustration, lack of accountability, and repeated runarounds from both parties. At this point, I am out {$3000.00}, and neither [REDACTED] nor [REDACTED] has taken full responsibility or offered a clear path to resolution. I am requesting immediate action to recover the missing funds and correct the reporting on my credit profile. Please treat this matter with urgency. I am prepared to escalate this issue further, including filing complaints with the [REDACTED] and any other relevant oversight bodies if necessary.

## P05 · C-081 = C-108（locked_detail，min_citations = 2）

**题目**：In June 2025 complaints against Chase with the sub-issue 'Cashing a check', did any consumer say the bank put a hold on, or would not release, a U.S. Treasury or IRS check they had deposited? Give two examples.

**criterion**：Relevant only if both are stated: (1) the consumer (or a joint payee) deposited or presented a check issued by the U.S. Treasury or the IRS, and (2) the bank held the funds, would not release them, restricted or closed the account over it, or refused the check. Not relevant: holds on employer, personal, insurance or cashier's checks; U.S. savings bonds; a Treasury check the consumer says they never deposited; stolen or altered checks.

### 4. 14036853 · CA · 20250612 · 原 sheet 第 142 行

- 你的标注：`R?`
- 决定：r
- 理由：
- criterion 要改吗：

> I deposited a check via mobile deposit on [DATE]. The check is from the Dept of Treasury and it was flagged, they placed a hold for the funds to be released [DATE]. They sent an email to the Dept of Treasury on [DATE] to verify the check. They restricted and closed my account on [DATE].... It's now [DATE].... I verified the check status through the Dept of Treasury check verification system ( TVCS ) and it's been verified and paid. Chase bank claims they have to wait for the email confirmation from the Dept of Treasury even though TVCS shows the check was paid and chase system showing the check was funded. It's been 90+ days and Chase is illegally holding my funds beyond a reasonable timeframe.

## P06 · C-082（locked_detail，min_citations = 1）

**题目**：In credit card complaints against the Army and Air Force Exchange Service received in May 2026, did anyone serving in the armed forces say the issuer would not reduce the interest rate on their card even though the law entitles people in the military to that? Give an example.

**criterion**：Relevant only if the consumer says they are entitled to a lower interest rate on this card under a legal protection for military members (the federal Servicemembers Civil Relief Act or a state law) AND that the issuer did not apply it (interest still charged above it, or the request refused or ignored). Not relevant: interest complaints with no claim to a military protection (for example how payments are split across promotional balances); purchase disputes; credit reporting.

### 5. 22626568 · LA · 20260527 · 原 sheet 第 165 行

- 你的标注：`R? The narrative is not explicit, but the sub issue from Fees or interest?`
- 决定：d
- 理由：interest rate is not mentioned in the ticket
- criterion 要改吗：

> I have twice requested Military Star apply the Louisiana SCRA law to my account and my wife 's ( [REDACTED] ) accounts. We provided a copy of the law, a request, and a copy of my orders showing my wife was included. Military Star denied our requests stating that the LA law does not apply. Louisiana Statute Title 29:312 clearly applies to charge cards.

## P09 · C-087（locked_detail，min_citations = 2）

**题目**：Between January 2025 and June 2026, under the credit card sub-issue 'Credit card company forcing arbitration', did any Amex customer say they started arbitration as the card agreement requires and Amex then failed to take part or to pay its share of the fees? Give two examples.

**criterion**：Relevant if the consumer says an arbitration claim was filed under the cardmember agreement and American Express did not participate, did not pay the arbitration fees, or otherwise did not honour the clause. Not relevant: a narrative that only mentions that the agreement has an arbitration clause or asks for a copy of it; merchant chargeback disputes; account reviews or closures; travel complaints filed under this sub-issue.

### 6. 15109364 · CA · 20250807 · 原 sheet 第 224 行

- 你的标注：`R? Same as 15061062?`
- 你提到的 15061062 在这一列的标签：`R`
- 决定：r
- 理由：
- criterion 要改吗：

> I have a dispute with American Express regarding account ending in [REDACTED] which they refuse to resolve though customer service or their executive office.
>
> American Express cardmember agreement for this account requires mandatory arbitration for disputes.
>
> As specified in the agreement, arbitration was initiated by a claims notice sent certified mail [REDACTED], receipt of which was confirmed by email on [DATE] by the American Express Executive office.
> Arbitration case # [REDACTED] for account [REDACTED] is open with their specified arbitration organization, [REDACTED].
> American Express is refusing to participate in the mandatory arbitration proceedings and refusing all communication attempts from [REDACTED], the independent arbitration organization.
> This is in direct violation of the cardmember agreement.

### 7. 15147912 · CA · 20250807 · 原 sheet 第 225 行

- 你的标注：`R? Use template`
- 决定：r
- 理由：
- criterion 要改吗：

> I have a dispute with American Express regarding account ending in [REDACTED] which they refuse to resolve though customer service or their executive office.
>
> American Express cardmember agreement for this account requires mandatory arbitration for disputes.
> As specified in the agreement, arbitration was initiated by a claims notice sent certified mail [REDACTED], receipt of which was confirmed by email on [REDACTED] by the American Express Executive office.
> Arbitration case # [REDACTED] for account [REDACTED] is open with their specified arbitration organization, [REDACTED].
> American Express is refusing to participate in the mandatory arbitration proceedings and refusing all communication attempts from [REDACTED], the independent arbitration organization.
> This is in direct violation of the cardmember agreement.

## P12 · C-090（locked_detail，min_citations = 2）

**题目**：Did any of them say the bank would not accept a power of attorney? Give two examples.

**criterion**：Relevant only if a power of attorney existed and was presented, and the narrative says USAA would not honour, accept or act on it, for whatever reason it gave. Not relevant: estate or executor disputes after a death with no refused power of attorney; a power of attorney that was only planned or is mentioned in passing.

### 8. 14162311 · AL · 20250618 · 原 sheet 第 326 行

- 你的标注：`R?`
- 决定：r
- 理由：
- criterion 要改吗：

> My other living brother [REDACTED] has an attorney and petitions to be executor. [REDACTED] said [REDACTED] estate is {$75000.00}. I have a power of attorney for my mother [REDACTED]. USAA sent my deceased mother about [REDACTED] passing away. I sent in [REDACTED] behalf. Yet some how this attorney for my other living brother was able to find out [REDACTED] had {$75000.00}. And he didnt have any executor papers. ( Yes I was told the money would be sent to me ) Now I believe this lawyer of my other living brother [REDACTED] has managed to to get a hold of this {$75000.00}.
>
> Usaa is being unfair to me. Why did USAA allow my other living brother [REDACTED] to have this money but deny sending it to me.

## P16 · C-093（sql_to_rag，min_citations = None）

**题目**：CITIBANK, N.A.): In March 2026, which two companies received the most complaints with the sub-issue 'Funds not received from closed account'? For each of them, give one example where the consumer says the bank said it had sent, or would send, a check for the closing balance and the check never reached them.

**criterion**：Relevant only if both are stated: (1) the bank said it had sent, or would send, a CHECK for the balance of the closed account, and (2) the consumer had not received it when the complaint was written (a check that was then cashed by someone else also counts: it never reached the consumer). Not relevant: funds held with no check mentioned; a check that arrived but could not be cashed; payment by transfer.

### 9. 20778007 · NY · 20260330 · 原 sheet 第 442 行

- 你的标注：`R? Remaining funds would be mailed means using check i assume?`
- 决定：d
- 理由：YJ 2026-12-06 复核："mailed" 不等于明说 check，按 stated 规则降为 D
- criterion 要改吗：

> Citibank closed my checking and savings accounts after a review and stated in writing that any remaining funds would be mailed to me once the account was closed. My accounts were positive at the time of closure, with approximately {$2200.00} total across my checking and savings accounts. I have proof of activity on the account, including a completed {$1000.00} [REDACTED] payment from my Citi savings account, confirming funds were available. It has now been over [REDACTED] months, and Citibank is claiming that no money is owed to me while also refusing to provide a written accounting or explanation of how my balances reached [REDACTED]. I am requesting a full written transaction history from at leas [REDACTED] days before closure through the closure date, including any reversals, returned deposits, charge-offs, or internal adjustments. I am also requesting the immediate release of any remaining funds owed to me and written confirmation of when I will receive them.

## P17 · C-094（sql_to_rag，min_citations = None）

**题目**：WELLS FARGO & COMPANY): Which company received the most checking or savings complaints with the sub-issue 'Problem using a debit or ATM card' in the fourth quarter of 2025? For that company, give an example from the same quarter where the consumer says an ATM took the money from the account without giving any cash.

**criterion**：Relevant only if all three are stated: (1) the consumer themself tried to take cash out at an ATM, (2) the account was debited for that withdrawal, (3) they received NO cash from it, whether the machine failed or the transaction was cancelled. Not relevant: the machine gave part of the cash; cash DEPOSITS that were not credited or were retained; withdrawals made by a thief or scammer; a card the ATM could not read or kept; ATM fees; card purchases.

### 10. 18333310 · CA · 20251229 · 原 sheet 第 478 行

- 你的标注：`（空）`
- 决定：n
- 理由：
- criterion 要改吗：

> Went to the ATM to deposit cash. There were 3 bills, one 50 and two 20s. These were new bills. The Wells Fargo ATM located in [REDACTED] California on [REDACTED] rejected all of the new bills and when I opened to retrieve them, the money was balled up and one of the 20s was ripped. I called the customer service to let them know what happened. I honestly thought they were gon na tell me to bring the bill inside the branch when it opens but I was told We dont take mutilated funds. I would have to mail it in and hope I can get it back. Your ATM mutilated it. I have already written out my rent check and put my last in the bank to cover it and its now not. I do not have overdraft protection so my check will bounce. I will get a bounced check and a late fee from my property management company all because of Wells Fargo ATM.

## P23 · C-101（rag_to_sql，min_citations = None）

**题目**：Most Zelle complaints are filed against the consumer's own bank, but some name the company that operates the Zelle network itself. How many complaints received in 2025 were filed against that operator, across both products?

**criterion**：(rag_to_sql) Mark R if the text is about the product consumers call 'Zelle' AND the complaint is filed against Early Warning Services, LLC (see the company column); N otherwise. The point is to confirm the resolved company, not to find examples, so only the text around the name is shown; the full narrative is in testset/pools/C-101.jsonl.

### 11. 11647465 · NY · 20250118 · 原 sheet 第 726 行

- 你的标注：`（空）`
- 决定：r
- 理由：
- criterion 要改吗：

> I am writing to file a complaint Zelle regarding multiple overdraft fees I have incurred. Despite having sufficient funds when transactions were authorized, I was charged fees due to lagged posting of charges and credits. This issue aligns with the recent CFPB findings against Zelle for similar practices, where transactions settled with insufficient balances despite initially available funds. I believe these practices are unfair and request an investigation into my account transactions.

## P27 · C-109（parallel_compare，min_citations = None）

**题目**：Credit card): For Navy Federal complaints received in October 2025 with the sub-issue 'Company closed your account', compare credit cards with checking or savings accounts: how many complaints were there for each product, and for each give one example where the consumer says Navy Federal closed the account and is still holding money that belongs to them.

**criterion**：Relevant only if both are stated: (1) Navy Federal closed the account, and (2) money belonging to the consumer (a balance, a security deposit) had not been returned when the complaint was written. Not relevant: closures with no money said to be withheld; an account frozen or restricted but not closed; fraud disputes with no closure; card declines.

### 12. 16767818 · VA · 20251023 · 原 sheet 第 839 行

- 你的标注：`R?D?`
- 决定：r
- 理由：still holding 400
- criterion 要改吗：

> Navy Federal Credit Union has failed to act on repeated requests that my information be removed from its pre-selected credit card offers since it is highly unlikely that I would be approved, first because I had an account with NFCU closed in [REDACTED] with NFCU still holding over {$400.00} of my money ( not turning that money over to me for more than 2 months allegedly because the one person authorized to release my money to me was on a two month vacation! -- when business would allow such a critical job to be uncover that long? ) after my sponsor was charged with bank fraud ( I was never charged with any crime ), and second, I was told I was permanently blocked from membership when my then fiance, a member of NFCU, tried to open an account for me.

## P28 · C-109（parallel_compare，min_citations = None）

**题目**：Credit card): For Navy Federal complaints received in October 2025 with the sub-issue 'Company closed your account', compare credit cards with checking or savings accounts: how many complaints were there for each product, and for each give one example where the consumer says Navy Federal closed the account and is still holding money that belongs to them.

**criterion**：Relevant only if both are stated: (1) Navy Federal closed the account, and (2) money belonging to the consumer (a balance, a security deposit) had not been returned when the complaint was written. Not relevant: closures with no money said to be withheld; an account frozen or restricted but not closed; fraud disputes with no closure; card declines.

### 13. 16432614 · MI · 20251008 · 原 sheet 第 851 行

- 你的标注：`R?`
- 决定：r
- 理由：
- criterion 要改吗：

> CFPB Complaint Navy Federal Credit Union [REDACTED] My secured credit-card account with Navy Federal Credit Union was closed around [DATE] without any written or electronic notice. I never received a closure letter, explanation, or final statement showing how my {$200.00} security deposit was handled. The account was a {$200.00} secured card opened on [DATE].
>
> After the closure, all three credit bureaus began reporting inconsistent and inaccurate information about the same account. [REDACTED] lists it as Paid, Closed Closed at credit grantors request with [REDACTED], [REDACTED], and [REDACTED] late payments, which is impossible because a [REDACTED] delinquency can not appear twice in consecutive months. [REDACTED] lists the account as [REDACTED] days past due Canceled by credit grantor with [REDACTED] and [REDACTED] lates. [REDACTED] lists it as Not more than [REDACTED] payments past due Closed with [REDACTED] and [REDACTED] lates. Each bureau shows a {$0.00} balance, proving the account was paid, yet the reported payment history and closure reasons differ and misrepresent my payment performance.
>
> I never received any written or electronic notice that my secured card was being terminated or closed, as required by 12 C.F.R. 1026.11 ( c ) ( 2 ) under the Truth in Lending Act ( 15 U.S.C. 1637 ). That rule requires a creditor to provide notice before or promptly after termination or suspension of a credit card plan. Navy Federal also has not provided any accounting or explanation regarding my {$200.00} security deposit, as required by 12 C.F.R. 1026.12 ( d ) ( 3 ), which mandates refund of the security deposit once the account is paid in full and closed.
>
> Because Navy Federal reports the account with a zero balance, the deposit should have been refunded in full. If the credit union contends it applied the {$200.00} to any debt, it must provide documentation showing when and how the deposit was used and the contractual authority permitting that application. In the absence of such documentation, the funds remain my property and must be refunded immediately.
>
> These actions and reporting errors constitute violations of : Truth in Lending Act ( 15 U.S.C. 1601 et seq. ; 12 C.F.R. 1026.11 ( c ) ( 2 ) and 1026.12 ( d ) ( 3 ) ) failure to give required notice and refund the security deposit.
>
> Fair Credit Reporting Act ( 15 U.S.C. 1681e ( b ), 1681i ( a ), and 1681s-2 ( a ) ( 1 ) ( A ) ) failure to maintain maximum possible accuracy and reinvestigate inconsistent data.
>
> Michigan Consumer Protection and Collection Practices Acts ( MCL 445.251 et seq. ) misrepresentation of a consumers credit standing and retention of funds without lawful basis.

## P31 · C-111（parallel_compare，min_citations = None）

**题目**：FL): Compare California and Florida on 2025 credit card complaints with the sub-issue 'Problem with balance transfer': how many came from each state, and for each give one example where the transfer was shown as completed but the other creditor never received the money.

**criterion**：Relevant only if both are stated: (1) the card issuer processed, sent or showed a balance transfer as completed, and (2) the creditor or account that was to be paid had not received the money when the complaint was written. Not relevant: a transfer that arrived late but did arrive; fees, rates or promotional terms of a transfer; a transfer that was refused or never started; moving money between the consumer's own deposit accounts; letters 'transferring liability' for an account.

### 14. 15096765 · FL · 20250805 · 原 sheet 第 924 行

- 你的标注：`R?`
- 决定：r
- 理由：he card issuer sent the balance transfer
- criterion 要改吗：

> On [DATE], I initiated a credit card balance transfer from Citibank to [REDACTED] a routine transaction that should have taken days.
>
> Its now [REDACTED], and Citi still cant tell me where the money went.
>
> The money never reached [REDACTED].
>
> It never posted to an account in my name.
>
> And most concerning of all Citi has no proof of where the funds were actually sent.
>
> I've made countless calls. Filed multiple disputes. Asked for documentation. Escalated through every channel available.
>
> And yet : * No resolution.
>
> * No transparency.
> * No accountability.
>
> For a global financial institution, this kind of negligence is not just frustrating it's unacceptable.
>
> This isnt a small error. Its {$8000.00}. Its time. Its trust lost.

# B. 概括题（C-091、C-092）的 R?：判分只要求"至少一条引用在 relevant_ids 里"，风险低（17 条）

## P13 · C-091（summary，min_citations = 2）

**题目**：For SoFi checking or savings complaints received in the first quarter of 2026 with the sub-issue 'Problem accessing account', what reasons do consumers give for not being able to get into their accounts? Cite at least two complaints.

**criterion**：Relevant if the narrative states why the consumer could not access the account (freeze, restriction, closure, fraud lock, log-in failure). Not relevant: a narrative that names no access problem.

### 15. 18666253 · FL · 20260112 · 原 sheet 第 358 行

- 你的标注：`R? The consumer placed a restriction on his account`
- 决定：r
- 理由：
- criterion 要改吗：

> Summer [REDACTED] I placed a restriction on my account due to a SSN leak that did not result in any issues [DATE] called SoFi to lift restriction who told me that it will take up to 21 days for the restriction to be lifted [DATE] after multiple calls placed between [DATE] and [REDACTED] I called back and was told I had a court order placed that day - spoke to [REDACTED] ( SoFi Banking Department Account Manager ) informed me that the restriction on my account had been approved to be lifted however a court order was placed on my account that same day and therefore my account remained restricted. Call was disconnected.
>
> - called back and was connected to [REDACTED] ( SoFi Banking Department Account Manager ). Was told that it was a levy that was placed [DATE]. Was told that I will receive email with more information through email within 24 to 48 hours [DATE] spoke to another account manager who stated that they could not give me any more information and to wait for an email [DATE] spoke to [REDACTED] ( business department ) who said that I should expect an email or call from an account manager ( no timeframe given ). While on hold I was disconnected- called back and spoke to another account manager from the business department. Disconnected while on hold - called back and got connected to [REDACTED] again. Was told that a complaiont was placed on [REDACTED] and the escalation team should be reaching out to me withion 24 to 48 business hours through phone or email - placed a complaint online with the consumer financial protection buearu

### 16. 18983666 · OK · 20260124 · 原 sheet 第 359 行

- 你的标注：`R?`
- 决定：r
- 理由：
- criterion 要改吗：

> I had my wallet and phone stolen on [REDACTED]. Someone had placed several fraudulent charges on my account. I notified sofi immediately and they didn't even put my account on hold they said in order for me to dispute the transactions they had to post. Meanwhile I still have to pay bills, rent etc. So we order a new debit card then my account says restricted after disputing {$820.00} in charges with customer support. They said they are closing my account but will not tell me where my {$820.00} is going. I am requesting they mail me a check immediately in the amount of {$820.00} that is my rent money and im being punished because someone stole from me. This has never happened to me before and this is my first time ever having a card/wallet/phone stolen. I read online that they do not even have a fraud department. I just want to make sure my funds are handled correctly.

### 17. 19611767 · MA · 20260219 · 原 sheet 第 361 行

- 你的标注：`R?`
- 决定：d
- 理由：mention close but gives no reason
- criterion 要改吗：

> My SoFi personal account was frozen in early [DATE] 2025 and remained completely locked until it was closed by SoFi around [REDACTED]/[REDACTED]/. During this entire three-month freeze, I was denied access to my balance of {$18000.00}. Upon closure, SoFi informed me that these funds were returned via ACH to the originating business account.
>
> The receiving bank for the originating business account has no record of this return. They have requested the standard 15-digit ACH Trace Number to locate the missing funds in their system. I have contacted SoFi customer service multiple times to obtain this trace number. I am continually told that because my account is closed, customer service can no longer access my records to provide the transfer details.
>
> Under the Electronic Fund Transfer Act ( Regulation E, 12 CFR 1005.11 ), financial institutions are required to comply with error resolution procedures when a consumer properly asserts an error, even if the account has been closed. Withholding the trace number prevents the receiving bank from locating my money, effectively leaving {$18000.00} in limbo and in direct violation of your record-keeping and error resolution obligations.

### 18. 20184388 · CA · 20260311 · 原 sheet 第 363 行

- 你的标注：`R?`
- 决定：r
- 理由：
- criterion 要改吗：

> My accounts have been compromised on more than one occasion by someone using the banks online portal to move money between my external accounts and then move the money to outside sources via the app or online portal. Due to the suspicious activity. The decision to close my accounts and boot me out of their banking system has been made. I did nothing wrong. I alerted them when I noticed suspicious activity. Worked with them on resolution. Allowed them to change my account numbers etc. and the activity would start again. I am not receiving any explanation. I am not receiving any info on the suspected activity. Just notice that a violation occurred. I restate that I have done nothing wrong.

## P14 · C-092（summary，min_citations = 3）

**题目**：What kinds of problems do consumers describe in Wells Fargo credit card complaints with the sub-issue 'Problem with cash advances', received between January 2025 and June 2026? Cite at least three complaints.

**criterion**：Relevant if the narrative describes a problem with a cash advance on a Wells Fargo credit card (fees, a transaction treated as a cash advance, limits, interest). Not relevant: a narrative under this sub-issue that is about something else.

### 19. 11563673 · CA · 20250116 · 原 sheet 第 374 行

- 你的标注：`R?`
- 决定：r
- 理由：
- criterion 要改吗：

> My card was affected by a series of unauthorized charges. Whoever it was, withdrew several hundreds on my checking account using ATM in [REDACTED] location on [DATE]. It also continues with my credit card with someone withdrew cash advantage at the same ATM on the same day twice with {$500.00}. I got charged with a cash advantage fee of {$25.00} two times.
>
> I filed a claim with Wells Fargo regarding the charges since I had my card with me the whole time and I don't even live near that ATM location. Wells Fargo submitted my claim and refunded only once out of the two charges. However, today [REDACTED] Wells Fargo said they denied my claim since I had my card and the activity could only be done in person. I asked whether they had research the location and check security camera of the ATM and investigate the suspect and they said they can't help. I reinstated that I don't live anywhere near that location and the amount of unusual activities but they denied and said it's out of the reach. They said the claim is now closed so I officially lost {$500.00} plus {$25.00} and all the cash advantage fees and interests I incurred during that time.
>
> I just want the charges to be refunded.

### 20. 12667357 · NJ · 20250326 · 原 sheet 第 375 行

- 你的标注：`R?`
- 决定：r
- 理由：
- criterion 要改吗：

> during [REDACTED] there have been made a ballance transfer from a credit card to Wells Fargo in sum of {$3000.00} with the following adversized features : [REDACTED] month credit - no interest computed on this credit My Understanding was that for 14 month I could pay {$0.00} and pay ballance in month [REDACTED] I actually decided to pay a monthly $ [REDACTED] In [REDACTED] I needed to use the overdraft that during [DATE] and [DATE] in [REDACTED] accrued to {$630.00} of which the transaction on the [DATE] was payed the next days on [DATE] Wells Fargo , was putting the [REDACTED] credits in the same bucket as a credit, although one was interest free and the other one was not.
>
> In this way, the payment I made on [DATE] ONLINE TRANSFER REF # [REDACTED] TO [REDACTED] ON [DATE] {$550.00} and the [REDACTED] [DATE] ONLINE TRANSFER REF # [REDACTED] TO [REDACTED] OVERDRAFT CREDIT {$50.00} were covering the total of the overdraft Having all credits in a bucket, Wells Fargo considered all this money as part of the Ballance transfer and not for Overdraft. This way, after 3 month from that time, I still have a ballance of cash advanced of {$52.00}

### 21. 12742158 · TX · 20250331 · 原 sheet 第 376 行

- 你的标注：`R?`
- 决定：r
- 理由：
- criterion 要改吗：

> On [DATE] my Wells Fargo credit card account was compromised. {$1000.00} in credit cash advances were taken from my card and [REDACTED] checking accounts were fraudulently opened in my name and the cash advances were subsequently transferred and withdrawn, via ATM, within [REDACTED] hours of opening the fraudulent accounts. [REDACTED] complaints were made on all [REDACTED] accounts on the very same day. [REDACTED] days later after speaking to several employees, most who had no clue what they were, and [REDACTED] which hung upon on me, I have a total of {$1000.00} balance that should reflect as {$0.00} and [REDACTED] information as to when my account will be made good.

### 22. 14889064 · TX · 20250726 · 原 sheet 第 378 行

- 你的标注：`R?`
- 决定：r
- 理由：
- criterion 要改吗：

> I received a call from the Wells Fargo fraud department number ( [REDACTED] ( [REDACTED] ) [REDACTED] ) directly after receiving a text message from them asking about a charge I didnt recognize.
> I answered the phone call and they began telling me that multiple other charges were coming in on my account. They said they were going to transfer money into my account and somehow they managed to transfer funds from my credit line into my checking account. Wells Fargo tells me that all transactions came from my phone but I DID not transfer funds from my credit line into my checking and Wells Fargo is saying they dont know how the scammers were able to transfer the funds.
> Wells Fargo is declining my claim and because of their inability to protect my credit line the scammers were able to transfer funds into my checking account and talk me through transferring those funds to [REDACTED]. I originally had {$9.00} in my account that morning. Had the scammers NOT been able to access my credit line then no money would have been in my checking account for the scammers to steal in the first place.
>
> Due to Wells Fargos inability to keep the scammers out of my credit line I am now out {$3000.00} on top of WF charging me nearly {$500.00} in cash advance fees even though I was not the individual who asked for those funds to be transferred.
>
> Upon talking to Wells Fargo and getting the run around they continue to decline my claims and even told me that I benefitted from the cash advances The bank has no answer as to how my credit line was gotten into but have told me it is not their responsibility to find out how my account was hacked/how the scammers were able to request the transfers in the first place.
> I want Wells Fargo to hold themselves accountable for allowing the scammers to have access to request the transfers in the first place because had that no been possible I wouldnt be out $ [REDACTED]

### 23. 15619270 · CA · 20250830 · 原 sheet 第 379 行

- 你的标注：`R?`
- 决定：r
- 理由：
- criterion 要改吗：

> [DATE]. Well Fargo. [REDACTED]-approximately [REDACTED] for {$1600.00} was made on my from my active cash account to my checking account. I did not authorize this transaction.
> I asked them to research where and who did this. The information was not provided and they denied a refund.
> I received a phone call [REDACTED] stating it was Well Fargo doing an federal investigation and asked me to walk into Wells Fargo and do a transfer because someone was about to do a wire transfer from my checking account and I would lose all my money for 6 months or so if I didnt do this transfer immediately for [REDACTED] $ He said they would add the {$8000.00} and then they would instruct me how to deposit it into a secure account that no one could access. At this point I believe him, but I had no idea they did a cash advance from my credit card. I didnt want to lose my money so I went to Well Fargo in [REDACTED]. The fraudster said that it was an inside job and dont mention anything to the tellers. I took out {$8000.00} and filled their instructions. He had me add a card to my wallet and go through [REDACTED] in ATM and tap my phone and deposit. After this he shut down my phone and I lost my information. I realized I was scammed and called Wells Fargo immediately. They put a hold on my accounts and issued new ones next day. I called police and filed a police report. I tried to talk to bank manager but wasnt there. They denied the fraud claim for {$1600.00} which I never made. I asked them to check deposits that day to get more information on where the money went and an [REDACTED] address where the cash advance was made from. They did nothing no research just said I signed for withdrawal. I want more research to be done on my behalf, and what paze is because I never signed up for this. Well Fargo just did as little as possible and I am very disappointed and so angry. I will no longer have any accounts with them.
>
> [REDACTED] him My

### 24. 15663655 · FL · 20250902 · 原 sheet 第 380 行

- 你的标注：`R?`
- 决定：r
- 理由：
- criterion 要改吗：

> I never authorized Wells Fargo to use my Wells Fargo credit card as overdraft protection for my checking account. I didn't know they had done it previously on [REDACTED] occasions. They took cash advances from my card without my permission and the amount advanced was ALWAYS much more than the amount needed to cover the overdraft. And they took this money before deposits were made that would have made it unnecessary. I complained around [DATE] when it happened and feel like I was misled and told I was not charged an overdraft fee. This was a bank curtesy. I didn't think they were allowed to take a cash advance from my credit card so didn't know it was happening like that. I went into the local branch on [DATE] where a [REDACTED] made it so my credit card could no longer be charged if my account was short a couple of dollars. I was expecting a call from the credit card company to see if they could remove the last [REDACTED] charges that I did notice and complained about. They never called me that I know of.

### 25. 15799239 · AZ · 20250908 · 原 sheet 第 381 行

- 你的标注：`R?`
- 决定：r
- 理由：
- criterion 要改吗：

> On August 16-18, 2025, I was the victim of a scam in which individuals impersonating Wells Fargo employees gained access ( without my consent ) to my personal information and initiated unauthorized credit card cash advances totaling ~ {$18000.00}. These funds were deposited into my checking account without my knowledge or consent.
>
> Following the cash advances, the scammer tricked me into transferring and withdrawing portions of the funds ( ~ {$9800.00} transferred to [REDACTED] and ~ {$10000.00} physically withdrawn under the scammers direction ). These withdrawals occurred under deception and were possible only because of the unauthorized cash advances.
>
> I immediately reported the fraud to Wells Fargo and filed reports with the FTC, [REDACTED] Police Department ( case number [REDACTED] ), [REDACTED] ( case number [REDACTED] ), and U.S. Postal Inspection Service ( case number [REDACTED] ). I also froze my credit, changed passwords, and obtained an IRS PIN.
>
> Wells Fargos executive office denied reimbursement, claiming I received the benefit of the proceeds because the cash advances were deposited into my checking account and that the {$9800.00} [REDACTED] transfer was authorized. I did not use or benefit from the {$18000.00} ; the funds were misappropriated by the scammer. I was deceived into making the {$9800.00} transfer, and I withdrew ~ {$10000.00} in cash under the scammers direction, which was intercepted by the [REDACTED]. None of these funds were under my independent control.
>
> I acted in good faith and did not benefit from any of the money. Under Regulation Z ( 12 CFR 1026.12 ( b ) ), these cash advances qualify as unauthorized transactions, and I am entitled to reimbursement. I request that the CFPB investigate Wells Fargos denial and enforce Regulation Z protections to reimburse the unauthorized credit card cash advances.

### 26. 16155063 · CA · 20250924 · 原 sheet 第 382 行

- 你的标注：`R?`
- 决定：r
- 理由：
- criterion 要改吗：

> This is my second complaint about illegal cash advances of {$7400.00} dollars were made in my credit card account. My phone got stolen and bank account was hacked. Once that happened I notified WellsFargo about the illegal transactions that were being made. Immediately they froze my accounts but the cash advances already went through. The amount owned is still in my credit card account and interest are being charged monthly for a transaction I didnt not authorize. I have filed many complaints to them since this happened in [DATE] but they pretty much washed their hands saying that I was aware of those transactions and nothing can be done. I have being calling them and they just keep transferring me from [REDACTED] department to another. All they come up with is that Im responsible for those charges and nothing can be done. I can not file a police report because the incident happened in [REDACTED]. I have send a written letter to the WellsFargo fraud department and I will continue sending them until they take responsibility and deal with this fraudulent charges. I continue filing a complaint against the bank until this issue gets resolved.

### 27. 16174649 · FL · 20250925 · 原 sheet 第 383 行

- 你的标注：`R?`
- 决定：r
- 理由：
- criterion 要改吗：

> [REDACTED] On [DATE], I noticed a {$1000.00} cash advance on my credit card. I immediately called the bank the same day, and they informed me that the money had been transferred from my credit card to my checking account. However, my checking account balance never increased by that amount. I reported the issue to the BBB, but it was not resolved. The bank then reported this transaction to the credit bureau, which has negatively affected my credit.

### 28. 16421740 · CA · 20251007 · 原 sheet 第 384 行

- 你的标注：`R?`
- 决定：r
- 理由：
- criterion 要改吗：

> Illegal cash advances were made when my account was hacked [REDACTED] [DATE]. My cellphone was stolen and the hacker hacked my account. Around {$7000.00} dollars was taken as a cash advances and withdrew/stolen from my account without my knowledge. My accounts were frozen but the cash advances had already gone through. The bank WellsFargo has done nothing to fix this problem and they are refusing to refund me back the money. I have file many complaints to the corporate office and only get an answer stating that it I had knowledge of this illegal cash advances. They refuse to refund my money and they keep charging me interest payments every month.

### 29. 18662214 · CA · 20260112 · 原 sheet 第 386 行

- 你的标注：`R?`
- 决定：r
- 理由：
- criterion 要改吗：

> Requested Wells Fargo to reverse {$10000.00} cash advance from my Wells Fargo Visa made on [REDACTED]. I did not make this transaction. My Identity was stolen, and I believe someone made the fraudulent transaction online. There were other unsuccessful attempts to withdraw money from my checking account. Wells Fargo sent me a letter about unusual activity on my account on [REDACTED]. I closed my checking & savings accounts and opened new ones in person at the bank. There was no mention about the cash advance at that time.
>
> I noticed a {$10000.00} cash advance was made on my Wells Fargo Visa when I opened my [REDACTED] bill later that month. I filed a police report, case # [REDACTED] and filed an online claim. I opened a formal dispute via certified mail. Wells Fargo Fraud protection services sent me a letter and denied my claim. Their research shows " the activity was made through a secure online banking session made by me or someone who had the authority '' to do so. They closed my claim.

### 30. 20013928 · UT · 20260305 · 原 sheet 第 387 行

- 你的标注：`R?`
- 决定：r
- 理由：
- criterion 要改吗：

> I am writing to formally dispute unauthorized transactions on my account and to invoke my rights under the Fair Credit Billing Act ( 15 U.S.C. 1666 ) and Regulation Z. Disputed Amount : {$6900.00} and {$1800.00} Dates of Transactions : [DATE] I did not authorize the cash advance transactions referenced above. These transactions were initiated by an unknown third party who gained unauthorized access to my online banking profile as part of a documented impersonation scam. I did not request, approve, or consent to these advances, nor did I knowingly provide access credentials or authorization to any individual. The funds generated by these unauthorized cash advances were subsequently moved without my informed consent as part of the same fraudulent scheme. I reasonably believed I was communicating with legitimate bank fraud personnel at the time due to sophisticated impersonation and misrepresentation. At no point did I intend to obtain or transfer funds through a credit advance or authorize any such activity.

### 31. 23490321 · CA · 20260623 · 原 sheet 第 388 行

- 你的标注：`R?`
- 决定：r
- 理由：
- criterion 要改吗：

> On Friday, [DATE], at approximately [REDACTED], an individual gained unauthorized access to my Wells Fargo online banking account without my knowledge or consent. After accessing my account, the individual changed my password, preventing me from logging in and managing my accounts. While I was locked out of my account, the individual initiated a {$14000.00} cash advance on my credit card and transferred those funds into my checking account. The individual also transferred approximately {$35000.00} from my savings account into my checking account. Shortly thereafter, I received a phone call from a Wells Fargo phone number. The caller identified himself as a Wells Fargo fraud [REDACTED], provided a badge number, and claimed he was investigating suspicious activity on my account. He stated that my accounts had been compromised and that his objective was to help secure my funds by moving them into a new, protected account. The caller possessed extensive personal information, including my Social Security number and answers to my security questions. Given that he appeared to have access to confidential information that should have been protected by Wells Fargo, that I had already been locked out of my online banking account, and that the call appeared to originate from a Wells Fargo phone number, I reasonably believed I was speaking with a legitimate Wells Fargo representative. During the call, I received text messages containing verification codes, which the caller represented as part of the process of establishing a new secure account. He then instructed me to obtain a cashier 's check for the funds in my accounts and deposit it into the newly established account. Believing I was acting to protect my assets, I followed these instructions. After completing the deposit, I became concerned that something was wrong. Approximately [REDACTED] minutes later, I returned to the Wells Fargo branch on [REDACTED], in [REDACTED], CA and requested that the transaction be reversed immediately. I explained that I believed I had been the victim of fraud and that my life savings were at risk. The branch [REDACTED] informed me that the teller who processed the transaction had already left for the day and stated that there was nothing that could be done. I found this response unacceptable given the urgency and severity of the situation. The money was deposited into another Wells Fargo account, yet the manger was not able to do anything. Despite repeatedly requesting assistance and explaining that approximately {$48000.00} was at risk, I was unable to obtain meaningful help or intervention. The branch was able to place a hold on my account ; however, I was informed that no hold could be placed on the account into which the cashier 's check had been deposited. This response was difficult to understand, particularly given that Wells Fargo had been notified almost immediately that the transaction was fraudulent. I returned to the branch the following morning and was again told that little could be done beyond placing a temporary [REDACTED] hold on the newly opened account. Due to the holiday weekend, I returned on Tuesday, [DATE], at which time I was informed that all of the funds had been withdrawn and were no longer recoverable. A fraud claim was subsequently filed with Wells Fargo. During the investigation, Wells Fargo gave me approximately {$19000.00} back, saying that was all that could be recovered from the recipient account. However, Wells Fargo then indicated that the {$14000.00} cash advance, along with approximately {$700.00} in associated fees, would need to be returned to them from the recovered {$19000.00}. As a result, Wells Fargo is holding me responsible for a cash advance transaction that I neither authorized nor initiated. I am deeply concerned that Wells Fargo has not accepted any responsibility for the apparent compromise of my account security. Had the unauthorized individual been unable to gain access to my online banking profile and sensitive account information, these events would not have occurred. Additionally, I remain troubled by the branch [REDACTED] 's response when I reported the fraud immediately after the transaction occurred. I sought assistance within minutes of realizing I had been deceived, yet no effective action was taken to prevent the loss of my funds. I also do not believe Wells Fargo conducted a thorough or transparent investigation. At no point was I contacted to provide a detailed statement regarding the events. Furthermore, Wells Fargo has not provided documentation, evidence, or a clear explanation of its investigative findings despite multiple requests for information and clarification. I have filed a police report with [REDACTED] regarding this incident. Based on available information, I believe the perpetrator [REDACTED] have been operating from Florida. It is my understanding that Wells Fargo 's investigative team should be able to verify that the unauthorized account access and related activity originated from a location outside my state of residence. As a resolution, I respectfully request that Wells Fargo : [REDACTED] and permanently remove all charges, fees, and interest associated with the unauthorized {$14000.00} cash advance. In total now is approximately {$14000.00}. Reimburse the approximately {$35000.00} that was withdrawn from my savings account as a result of this fraud. Provide a complete explanation of its investigation, including the evidence and findings upon which its decisions were based. Explain why immediate action could not be taken after I reported the fraud at the branch shortly after the transaction occurred. I entrusted Wells Fargo with my life savings and expected reasonable safeguards to protect my accounts and personal information. The outcome of this incident has left me with less than {$5000.00} out of {$35000.00}, plus being asked to pay back {$14000.00} and has caused significant financial hardship. While I hope this matter can be resolved amicably, I am prepared to pursue all available legal remedies if necessary. Requested [REDACTED] I dispute Wells Fargo 's determination that I am responsible for the unauthorized {$14000.00} cash advance and associated fees. I did not initiate, authorize, or benefit from this transaction. The cash advance was completed only after an unauthorized party gained access to my account and changed my credentials, preventing me from accessing my online banking. I also request reimbursement of the approximately {$35000.00} that was removed from my savings account as a result of this fraud. I reported the fraud to Wells Fargo immediately after recognizing that I had been deceived and returned to a Wells Fargo branch within approximately [REDACTED] minutes of the cashier 's check deposit in an effort to stop or reverse the transaction. Despite this prompt notification, Wells Fargo failed to prevent the loss of my funds. Additionally, I request that Wells Fargo provide : A complete explanation of its investigation and findings ; Documentation supporting its conclusion that I am responsible for the cash advance ; Records showing when and from where my online banking credentials were changed and accessed during the incident ; An explanation of what actions were taken after I reported the fraud in person at the branch ; and An explanation of why the transaction could not be stopped or reversed after Wells Fargo was notified. This incident resulted in the loss of nearly all of my life savings despite my prompt efforts to report the fraud and mitigate damages. I am requesting that Wells Fargo reverse the unauthorized cash advance and related fees, reimburse the funds lost as a result of the fraud, and provide a full accounting of its investigation and handling of this matter.

# C. D / N 之间：只影响失败诊断，不影响 gold（18 条）

## P05 · C-081 = C-108（locked_detail，min_citations = 2）

**题目**：In June 2025 complaints against Chase with the sub-issue 'Cashing a check', did any consumer say the bank put a hold on, or would not release, a U.S. Treasury or IRS check they had deposited? Give two examples.

**criterion**：Relevant only if both are stated: (1) the consumer (or a joint payee) deposited or presented a check issued by the U.S. Treasury or the IRS, and (2) the bank held the funds, would not release them, restricted or closed the account over it, or refused the check. Not relevant: holds on employer, personal, insurance or cashier's checks; U.S. savings bonds; a Treasury check the consumer says they never deposited; stolen or altered checks.

### 32. 13950703 · NY · 20250607 · 原 sheet 第 138 行

- 你的标注：`N/D?`
- 决定：d
- 理由：
- criterion 要改吗：

> On [DATE] Chase bank took out {$2600.00} out of my checking account. With a noted message saying The treasury check you deposited on [DATE] was reclaimed by the Treasury for an unauthorized negotiation. I never Ever deposited a treasury check. After speaking with several customer claims agents they said they would investigate only for them to close the claim and try to say that I walked into a bank and showed ID and my bank card and that the teller cashed the check against my account which the check was not even in my name. It wasnt Me i told them they are wrong they allowed a complete stranger to do this and cashed a check thats also not in my name. After a month and a half of calls and going into my local branch, and the employee fighting on my behalf we were able to get a image of the check and u can see its a treasury check with someone elses name on it with they signature and they forged my signature under theirs to endorse the check. We also found out this was done in a completely different state that i dont live in. Its The banks negligence that they gave away money with out due diligence, and i have to suffer the consequences and have my money taken out of my account which should have never happened. THIS WAS FRAUD PLAIN AND SIMPLE! ( also the only ID I USE IS MY PASSPORT )

### 33. 13952587 · AZ · 20250607 · 原 sheet 第 139 行

- 你的标注：`D? This is different question as it only mentions income tax return check, which should be issued by Treasury?`
- 决定：d
- 理由：not mention who issued it
- criterion 要改吗：

> Description I deposited my income tax return check that was issued to my wife and I into my account. It was signed by both of us. The check was deposited into my bank account only since my wife is in the process of getting her green card, so she is unable to open a bank account under her name without a social security number. The check was placed on hold, I am guessing because of the amount. 2 days before ( [DATE] ) the check funds are cleared ( [DATE] ) the bank reached out to me to contact the,, which I do. They say they need to verify my wife and speak with her. I give them her phone number, which she has under my [REDACTED] account, and they say they can not use that number since it is not registered to her. They say they can only call numbers that are registered to the person they are looking to verify. I explain to them she is unable to open anything in her name since she is not a citizen and does not have a social security number yet. They say without this they will keep the money up to 3 years and close my account on [DATE] ( approx. 3 weeks from now ). Until the close my account on that day, my account will be frozen and I am unable to access my funds. I did go into a local bank with my wife and spoke with the manager. He verified my wife 's ID, passport, signature and phone number. The bank would still not release my account and funds without the phone number. My next step was to try and open an account in her name, which I was unable to without a social security number. My money now just sits in the bank unable to be touched. I have bills, mortgage, car payment, and just everyday necessities like food to purchase and I am unable to. We were finally able to get a social security number for my wife. We opened a phone line through [REDACTED] under her name only, we opened another bank account in her name only and the new [REDACTED] number, we opened [REDACTED] credit cards in her name only with that new [REDACTED] number, and they still will not verify the phone number under her name. I have received lates fees on payments because all my money is frozen. We are using credit cards to buy basic needs like food.

## P08 · C-086（locked_detail，min_citations = 2）

**题目**：Among 2025 credit card complaints from Michigan against Synchrony with the sub-issue 'Charged too much interest', did any consumer say they financed dental work and were then charged interest they did not expect on that promotional plan? Give two examples.

**criterion**：Relevant only if the narrative itself says the purchase was dental treatment AND the complaint is about interest charged on that promotional / deferred-interest plan. Not relevant: deferred interest on other or unnamed purchases (a health-care card name alone does not make it dental); interest after a payoff; a dental purchase with no interest complaint.

### 34. 12859367 · MI · 20250407 · 原 sheet 第 199 行

- 你的标注：`D? The case talks about the rate after the promotion period`
- 决定：r
- 理由：
- criterion 要改吗：

> I had dental work done in [REDACTED] of 2024. I wasn't able to pay the amount out of pocket, but really had no option as it was a root canal and a crown. The dental office offered me a credit application for Synchrony Bank that offered 12 months for [REDACTED] interest. So I applied and was accepted.
>
> The bill from the dentist was a little over {$3400.00}, which I have been making payments on every month. I paid down roughly {$2000.00} of the original bill.
>
> But it turns out Synchrony has been saving up all that interest, and once the introductory rate is over, they bill you the full amount at 33 % interest. So I just got hit with an interest charge of {$1500.00} in a single month.
>
> This is predatory lending.

### 35. 17187433 · MI · 20251112 · 原 sheet 第 205 行

- 你的标注：`D? Need discussion`
- 决定：r
- 理由：YJ 2026-12-06 复核：按 criterion 两条（牙科 + promo plan 上的利息）判，promo 期长短不是条件
- criterion 要改吗：

> My son had a dental procedure done at the beginning of [REDACTED]. The dental office required payment up front. Opening a Care Credit card was the only option to finance the procedure. I was under the impression that we had 12 months to pay the balance before being charged interest. Looking back at the paperwork and the statements, we were only given six months to do so. When I requested a reduction in interest I was denied. I offered to pay the principal and was told they couldn't do anything about the interest. I think it's unfair that something healthcare related would be subject to interest at all and that the company would be so unwilling to negotiate or help come to a compromise or solution.

## P11 · C-089（locked_detail，min_citations = 2）

**题目**：In 2025 credit card complaints against Amex with the sub-issue 'Problem with fees', did any consumer say the card issuer closed their account and then refused to refund the annual fee it had charged? Give two examples.

**criterion**：Relevant only if all three are stated: (1) an annual fee was charged, (2) the ISSUER closed or cancelled the account, (3) the fee was not refunded, in full or pro rata. The narrative does not have to say a refund was requested, and how long after the fee the closure came does not matter. Not relevant: the consumer cancelled the card themself (inside or outside the refund window); annual fee complaints with no closure; late fees.

### 36. 13347186 · IL · 20250505 · 原 sheet 第 280 行

- 你的标注：`D? hard to tell if the fee was charged or not from the narrative`
- 决定：d
- 理由：
- criterion 要改吗：

> I applied for an American Express card and was approved. I made around {$400.00} in transactions, which I paid in full. While traveling, I was unable to complete their identity verification process in time. I later submitted a notarized letter verifying my identity, but despite that, American Express closed my account without my authorization.
>
> Recently, I received an email from Amex attempting to charge me an annual fee on this closed account. I believe this fee is improper since the account was closed by the company, not by me, and I had already paid the full balance. The account was never fully activated due to the identity hold.
>
> I request that the annual fee be removed, that no additional fees be charged, and that my credit report is not negatively affected by this. I also request written confirmation from American Express stating that the account has a zero balance and no adverse credit action will be taken.
>
> I prefer written communication only via email or mail not by phone.

### 37. 13790966 · FL · 20250529 · 原 sheet 第 288 行

- 你的标注：`D? Not mention if the issuer refused to return the fee`
- 决定：r
- 理由：
- criterion 要改吗：

> I am submitting this complaint regarding what I believe to be an unfair and abusive practice by American Express. On [DATE], American Express charged my personal [REDACTED] account an annual fee of {$690.00} and {$190.00}. Shortly thereafter, they abruptly canceled my account without providing any of the benefits that are supposed to be associated with this premium fee. American Express typically reimburses fees for voluntary closures within 30 days. In this case, because it was closed for a " Business Reason '', they claimed this policy is not applicable and they essentially stole {$890.00}. I did not violate any of their terms or conditions. I was also assured via their phone customer service representatives that I would be reimbursed the fee.
>
> American Express promoted this card with a set of benefits that justified the high annual cost, such as travel credits, lounge access, and other perks. However, after the fee was posted and paid, the account was terminated before I could access or use any of these benefits.
>
> I had other cards with American Express for which I paid an annual fee but got at least partial value, and I am fine with paying the annual fee for those. What I am not fine with is to be charged such a substantial amount with no opportunity to realize any value. This is a predatory practice.
>
> I respectfully request the CFPB review this matter and hold American Express accountable for this abusive and unjustified business action.

### 38. 14481926 · CA · 20250705 · 原 sheet 第 294 行

- 你的标注：`D? Not mention who closed the card`
- 决定：d
- 理由：
- criterion 要改吗：

> My American Express [REDACTED] account was closed on [DATE], but the membership fee ( include main account and additional account, total {$890.00} ) for the new year was charged on [DATE], considering the charges is so close to the account closure time, I contact American Express multiple times to ask to refund my membership fee, but I never get it back and nor valuable response from their customer service.

## P12 · C-090（locked_detail，min_citations = 2）

**题目**：Did any of them say the bank would not accept a power of attorney? Give two examples.

**criterion**：Relevant only if a power of attorney existed and was presented, and the narrative says USAA would not honour, accept or act on it, for whatever reason it gave. Not relevant: estate or executor disputes after a death with no refused power of attorney; a power of attorney that was only planned or is mentioned in passing.

### 39. 16624283 · None · 20251016 · 原 sheet 第 336 行

- 你的标注：`D? It does not say power of attorney already existed and was presented to USAA.`
- 决定：d
- 理由：
- criterion 要改吗：

> MASTER COMPLAINT USAA Federal Savings Bank Subject : USAA Account Restrictions and Closures Servicemember & amp ; Family Financial Hardship / Request for Oversight Summary I am filing this complaint regarding USAA Federal Savings Bank, headquartered in [REDACTED], [REDACTED].
> On the night between [DATE] and [REDACTED] USAA abruptly restricted and subsequently closed all accounts belonging to * * me and my [REDACTED] adult childrenboth [REDACTED] servicemembers [REDACTED] * without prior notice, explanation, or opportunity to respond.
> This action instantly froze all of our funds, including military pay, VA benefits, and other deposits. USAA later informed us that the accounts would remain restricted for 60 days, after which funds might be issued by check. No immediate financial remedy or access option was provided.
> The restrictions have caused severe and ongoing hardship to three individuals who bank exclusively with USAA and hold no other accounts or credit cards.
> Because all our funds were frozen simultaneously, we were unable to send or receive money among each other, pay bills, or access essential goods, medication, and transportation.
>
> Individual Impact [REDACTED] : I rely on USAA for all of my monthly income and for access to medication and daily living expenses. The sudden freeze left me without the ability to pay for food, prescriptions, or travel. I will be caring for my daughters home and pets during her deployment.
> We are also in the process of establishing me as her dependent with [REDACTED], since she provides more than 50 % of my financial support. This freeze now prevents her from ( 1 ) providing that support and ( 2 ) submitting the required financial proof to [REDACTED] for dependency approval.
> In addition, we began receiving insurance cancellation notices from USAA citing non- paymentdespite the fact that payments could not process due to the account freeze. When I called for assistance, a USAA agent suggested I cancel all of our policies myself until we can pay again, which would leave us uninsured through no fault of our own.
> [REDACTED] : She is an [REDACTED] currently mobilized for pre- deployment in [REDACTED] and preparing to move to [REDACTED] She depends on USAA for her pay, [REDACTED], and deployment expenses. Because her accounts were frozen, she could not purchase uniforms, transportation, or gear required for mobilization. In addition, we had intended to have a Power of Attorney in place for me to assist with her finances during deployment, but that can not be implemented because USAA no longer allows me to maintain membership or access. This creates additional hardship for both of us while she serves overseas.
> [REDACTED] : He is an [REDACTED] stationed in [REDACTED], [REDACTED]. His checking account was restricted the same night as mine and his sisters. Two military paychecks have since been deposited into his frozen account, leaving him unable to access his income while in the field. He was also not able to properly prepare for his field exercise by not being able to purchase new uniforms and additional gear.
> Further, both servicemembers were unable to apply for USAAs own furlough or hardship assistance programs, and other banks denied them as well, because : New accounts require an established banking history and direct deposit within the past 30 days.
> Being in training or deployment made new account setup impossible.
> New accounts can not receive [REDACTED] or account-to-account transfers for several weeks.
> Because all three of us exclusively bank with USAA, this freeze effectively paralyzed an entire military family and prevented any internal financial support among us.
>
> Systemic Issues and Misconduct USAAs CFPB response contained multiple false statements. I can provide screenshots, chat transcripts, and dated records showing that : USAA failed to forward supporting documentation to its dispute department due to known internal system errors.
> USAAs online document-upload portal was malfunctioning for weeks, causing critical evidence for disputes to remain in route and never reach investigators.
> USAA was aware of these failures, as confirmed by its own representatives in chat logs.
> Following the account freezes, USAA issued automated insurance cancellation notices for alleged non-payment, even though the inability to pay resulted from the banks own restrictions.
> When contacted, USAA agents advised affected members to cancel their own insurance policies until they could pay again, compounding financial and legal risk for deployed servicemembers and dependents.
> Because of these unresolved documentation and system issues, USAAs internal system created artificial negative balances, triggering fraud alerts that escalated to account closures and family- wide restrictions.
>
> If USAA had processed our dispute evidence correctly, the supposed fraud pattern would never have existed, and this hardship would not have occurred.
>
> Applicable Laws and Concerns The conduct described appears to violate the following : 12 U.S.C. 5531 ( DoddFrank Act ) Unfair, deceptive, or abusive acts or practices.
>
> 50 U.S.C. 39014043 ( Servicemembers Civil Relief Act ) Failure to protect servicemembers financial access and dependents.
>
> Electronic Fund Transfer Act ( Regulation E ) Failure to provide notice or conduct reasonable investigation of reported banking errors.
>
> State consumer-protection and insurance laws Improper policy cancellation and denial of coverage resulting directly from a bank-initiated freeze.
> USAA has previously been sanctioned for similar misconduct ( CFPB Consent Order [REDACTED] ; OCC Cease-and-Desist Order [REDACTED] ). This situation shows those practices persist.
>
> Requested Action Conduct an immediate investigation into USAAs mass account restrictions impacting active-duty servicemembers and dependents.
> Verify whether these actions violate prior consent orders or federal consumer-protection statutes.
> Require USAA to restore access to funds or provide expedited relief to affected members.
> Compel USAA to reinstate or protect affected insurance policies that were canceled or placed at risk due to the banks own restrictions.
> Enforce restitution or compensation for damages caused by prolonged account freezes, policy cancellations, and false internal fraud designations.

### 40. 17957525 · MD · 20251204 · 原 sheet 第 345 行

- 你的标注：`?`
- 决定：d
- 理由：
- criterion 要改吗：

> [DATE] [REDACTED] became the Successor Trustee of the [REDACTED] Dated [DATE]. On [DATE], via [REDACTED], the notarized Affidavit by Attorney-in-Fact and Certificate of Trust F.S. [REDACTED] documents were delivered to USAA, Attn : [REDACTED], [REDACTED], [REDACTED], TX [REDACTED] along with a request to transfer ALL accounts for [REDACTED] into the name of the [REDACTED], [REDACTED], [REDACTED], Dated [DATE]. USAA put [REDACTED] account into the [REDACTED] and not [REDACTED]. As a result, when [REDACTED] passed away, USAA issued [REDACTED] checks to The " Estate of [REDACTED] '' and not to the " [REDACTED] '' and the checks can not be cashed. ( One checking account, one savings account, one renters account, one senior bonus check, one subscriber 's payout. ) The total is {$3600.00}. USAA has refused to help with this situation. [REDACTED] died [DATE], nearly 2 years ago. I am trying to work through the court system in Florida but it is very laborious and I have been unsuccessful.

## P14 · C-092（summary，min_citations = 3）

**题目**：What kinds of problems do consumers describe in Wells Fargo credit card complaints with the sub-issue 'Problem with cash advances', received between January 2025 and June 2026? Cite at least three complaints.

**criterion**：Relevant if the narrative describes a problem with a cash advance on a Wells Fargo credit card (fees, a transaction treated as a cash advance, limits, interest). Not relevant: a narrative under this sub-issue that is about something else.

### 41. 14117775 · PA · 20250617 · 原 sheet 第 377 行

- 你的标注：`N?`
- 决定：n
- 理由：
- criterion 要改吗：

> [REDACTED] on [DATE] 2025 I received a call from Wells Fargo [REDACTED]. They said that my identity had been stolen and [REDACTED] had been transferred from my credit card to my checking account. They had the following information to verify the were from Wells Fargo : The social security numbers of both me and my daughter ( my daughter and I share one account ) The two last transactions on both my checking and credit card.
> The amounts currently in all five of my accounts My address After giving me the information, he said that someone had stolen my id and the [REDACTED] division were trying to find out which teller was selling personal information at the Wells Fargo [REDACTED]. The person who was going to steal my identity was coming to the bank at [REDACTED] to pick up cashiers checks for the [REDACTED] that had been transferred into my account with my identity. I checked my banking app and I could see the transfer. I did not initiate any transfer, nor did I get a text verifying the transfer.
> [REDACTED] [DATE] 2025 I was instructed to go to the bank and withdraw the cash by check, but not to tell any of the tellers what was going on because they all were under suspicion for identity theft. I withdrew the cash and was told to deposit it at a different branch ( [REDACTED] ). I was told that my atm card had been compromised and they were uploading a new card to my digital wallet, which did happen.
> The new ATM card uploaded to my phone was fraudulent [REDACTED]/[REDACTED]/ 2025, I went and deposited the [REDACTED] cash to the ATM at the [REDACTED] branch. The last four numbers of the card used to deposit the money was [REDACTED]. I have the receipt.
> [REDACTED] [DATE] 2025. I spent two hours on the phone with Wells Fargo initially confirming the deposit, which then turned into a fraud claim.
> [REDACTED]/[REDACTED]/ 2025. I made a police report with the [REDACTED].
> [REDACTED]/[REDACTED]/ 2025. In a phone call to Wells Fargo about an update to my fraud claim, they stated it was rejected because they couldnt track the cash deposited in one of their own ATMS, despite me calling immediately afterward.
>
> Wells Fargo failed at four points : Not securing my personal information and it was a lot of information Not contacting me to confirm the transfer ( as banks usually do with a big deposit or withdrawal Not having a secure system for uploading digital wallet cards Not checking the ATM camera to prove that I was there, despite calling them immediately after

## P15 · C-093（sql_to_rag，min_citations = None）

**题目**：CITIBANK, N.A.): In March 2026, which two companies received the most complaints with the sub-issue 'Funds not received from closed account'? For each of them, give one example where the consumer says the bank said it had sent, or would send, a check for the closing balance and the check never reached them.

**criterion**：Relevant only if both are stated: (1) the bank said it had sent, or would send, a CHECK for the balance of the closed account, and (2) the consumer had not received it when the complaint was written (a check that was then cashed by someone else also counts: it never reached the consumer). Not relevant: funds held with no check mentioned; a check that arrived but could not be cashed; payment by transfer.

### 42. 20013003 · NC · 20260305 · 原 sheet 第 402 行

- 你的标注：`D? First said use check but then change to use electronic transfer`
- 决定：r
- 理由：
- criterion 要改吗：

> I deposited a check on [DATE] for {$3400.00} into my Chase Business Checking Account. The check amount represented a 50 % deposit on a roof replacement that was to be completed by my crew that week. On [DATE], my client informed me that the check had cleared her bank, [REDACTED]. However, I received a letter from Chase bank that they closed my business checking account on the same day I made the deposit. I have spoken with several people at Chase branches and through their business banking support phone number. At first, I was told that the funds ( via a check ) would be mailed to me at my business address but I have never received it. I was told today ( [DATE] ) that the funds were returned electronically to [REDACTED] and my client. If the funds cleared [REDACTED] and my client 's account, then Chase can not give those funds back to my client. I believe this money is still sitting in a suspense account or some other type of account at Chase. I asked my client today if she ever received an electronic credit for the {$3400.00} and she stated that she had not and even confirmed with [REDACTED] that no credit had been issued by Chase. The money rightfully belongs to me and my company and I would like for it to be returned as soon as possible.

### 43. 20037106 · FL · 20260306 · 原 sheet 第 404 行

- 你的标注：`N?`
- 决定：n
- 理由：
- criterion 要改吗：

> [REDACTED] deposited a cashiers check issued by [REDACTED] for [REDACTED] into its Chase Platinum Business Checking account on [DATE]. The deposit was accepted and posted to the account by JPMorgan Chase. Shortly afterward, the bank decided to close the account. After the account closure, Chase applied a transaction labeled Debit DDA Check Charge in the amount of USD [REDACTED] and the account balance was reduced to {$0.00}. However, the company did not receive the funds associated with the cashiers check nor any clear explanation regarding where the funds were sent. When we contacted Chase to resolve the issue, we were informed that the bank requires a phone verification from a branch of the issuing bank regarding the cashiers check. However, the issuing bank has confirmed that the check had already been processed and that such branch-level verification calls are not a standard or feasible procedure. As a result, [REDACTED] is unable to access funds that were legitimately deposited and accepted by Chase. We respectfully request that Chase clarify the disposition of the funds associated with the cashiers check and provide a reasonable method to release the funds to the company.

### 44. 20758563 · CA · 20260329 · 原 sheet 第 416 行

- 你的标注：`D? Chase didn't say they would use check to send the fund`
- 决定：d
- 理由：
- criterion 要改吗：

> Chase bank closed my account at [DATE], I have {$3000.00} still not received the fund check till now, I tired to call their customer service for many times during the past months, but they just keep giving me the different number.

## P16 · C-093（sql_to_rag，min_citations = None）

**题目**：CITIBANK, N.A.): In March 2026, which two companies received the most complaints with the sub-issue 'Funds not received from closed account'? For each of them, give one example where the consumer says the bank said it had sent, or would send, a check for the closing balance and the check never reached them.

**criterion**：Relevant only if both are stated: (1) the bank said it had sent, or would send, a CHECK for the balance of the closed account, and (2) the consumer had not received it when the complaint was written (a check that was then cashed by someone else also counts: it never reached the consumer). Not relevant: funds held with no check mentioned; a check that arrived but could not be cashed; payment by transfer.

### 45. 19978132 · FL · 20260304 · 原 sheet 第 427 行

- 你的标注：`D?`
- 决定：d
- 理由：
- criterion 要改吗：

> long time ago I have opened my account on this bank and after many time and many activities and transactions this bank has been restricted my account with many funds there, so after received the restriction notification I just contact support and go to offices many times and the baners never offer any solution because dont have any idea about that, so after that support on the line just said my account will be closed without any reason or more information so after many complaints and long long time waiting for my respective funds issued on the regular check is still not received anything, at this time need informationn about what are happening on this situation and what are the regulations based on your side for held my money and just earn interest on that?, I know this bank is going to be broken but after ask to attorneys this company/bank dont have any arguments for held my funds earning interest for the bank, so if need to make an other legal procedure or something please let me know, I will come to a news local channel for express and publish this history for able to obtain our attention, I just want cooperation on your side for solve this so I hope for that!

### 46. 20795863 · CA · 20260331 · 原 sheet 第 443 行

- 你的标注：`N?`
- 决定：d
- 理由：not mention check
- criterion 要改吗：

> My name [REDACTED] and i have account with citi [REDACTED] i deposite some cash ( [REDACTED] $ ) visit in branch after deposite the lady said your account is closed/Freeze.she denied to gave me my fund back due to this. she give me reciept and said that call to customer support they may be help you.Around [REDACTED] month i visit every week in the same branch and they just said that you got your money between [REDACTED] days.After one month then i visited in bank the employee said you didn't have any amount in your account and you can call to fraud dept.i have total money like [REDACTED] on the last day when i deposite cash But now anyone can not respond then i visit other branch but they help me a lot on the other hand they can not also provide my money back last [REDACTED] months i just waiting for it as well i borrow money from my friends also because i am thinking i get money in a week or [REDACTED] weeks But it just imagination i didnot pay anything i am not able to pay back my friend he is like a brother he helps me alot Now i am also so nervous if you can help me [REDACTED] bless you live long. [REDACTED] more thing everyone says that it may be problem by check bit i deposite check to visit in bank and they give me receipt as well also i got some money of this check as the same time i got it from one of my friend to pay the rent of [REDACTED] months i collect all money in this acccount.

## P18 · C-095 = C-111（sql_to_rag，min_citations = None）

**题目**：CA): Which state's consumers filed the most credit card complaints with the sub-issue 'Problem with balance transfer' in 2025? From that state and year, give one example where the consumer says the transfer was shown as completed but the other creditor never received the money.

**criterion**：Relevant only if both are stated: (1) the card issuer processed, sent or showed a balance transfer as completed, and (2) the creditor or account that was to be paid had not received the money when the complaint was written. Not relevant: a transfer that arrived late but did arrive; fees, rates or promotional terms of a transfer; a transfer that was refused or never started; moving money between the consumer's own deposit accounts; letters 'transferring liability' for an account.

### 47. 14903871 · CA · 20250727 · 原 sheet 第 513 行

- 你的标注：`D？`
- 决定：d
- 理由：
- criterion 要改吗：

> Date : [DATE] To : Wells Fargo [REDACTED]. [REDACTED] Email : [REDACTED] Subject : Formal Complaint Failed Balance Transfer ( Ref [REDACTED] ) Dear Wells Fargo [REDACTED], I am writing to formally complain about a failed balance transfer involving my Wells Fargo credit card account ending in [REDACTED]. I opened this account in response to a promotional mailing from Wells Fargo offering a 0 % interest rate on balance transfers for a period of approximately [REDACTED] months.
>
> I initiated a transfer of {$3900.00} to pay off a [REDACTED] credit card. Wells Fargo confirmed the transaction and provided a reference number : [REDACTED]. I reasonably believed the transfer had gone through. However, I later found out that the transaction was never processed and no one from Wells Fargo informed me.
>
> This lack of notification is unacceptable. I relied on the confirmation and assumed the balance transfer was complete. Instead, I have spent more than an hour on the phone between Wells Fargo and [REDACTED] trying to fix this issue. The failure to notify me, paired with a confirmation number, shows serious unprofessionalism and disregard for customers. A letter assuming one was sent is not sufficient for time-sensitive financial matters. You should have called or emailed me.
>
> Because of this mishandling, I am demanding the following : [REDACTED]. A written explanation of why the transfer was never completed.
> [REDACTED]. Proof of whether the transaction was attempted, and if so, why it failed.
> [REDACTED]. Written assurance that I will not incur any late fees, interest charges, or [REDACTED] score impact as a result of this.
> [REDACTED]. Compensation for the time, stress, and inconvenience caused by this failure including any consequences with [REDACTED].
>
> I expect a full written response within [REDACTED] business day.
>
> Sincerely, [REDACTED] Wells Fargo card ending in [REDACTED]

### 48. 16958603 · CA · 20251031 · 原 sheet 第 521 行

- 你的标注：`D?`
- 决定：d
- 理由：
- criterion 要改吗：

> On [DATE], I submitted a balance transfer request with Capital One. I did this because, as of my [REDACTED] statement on [DATE], my balance was up to {>= $1,000,000}. My credit line with [REDACTED] is {$13000.00}. I wanted to take advantage of a promotional [REDACTED] of 0 % for 12 months with Capital One if I did a balance transfer as well as alleviate the balance on my Chase card. I am having difficulties keeping up with my student loan debt, credit card debt, and sustaining my family. The balance transfer was processed by Capital One on [DATE]. I was informed that this would be reflected in my [REDACTED] account within [REDACTED] business days. I contacted [REDACTED] bank the morning of [DATE] because the balance transfer was never reflected in my account and now my credit card has surpassed my credit limit. [REDACTED] informed me that they had not received a balance transfer request and that I should contact the issuing bank. Shortly after I talked to [REDACTED], I called Capital One to which they informed me that they processed the balance transfer but for some reason it did not go through with the other bank. They proceeded to tell me that they were unable to determine why the balance transfer could not be communicated with [REDACTED] and cancelled the balance transfer. I informed Capital One that I did not want to cancel this balance transfer as I would have to wait another [REDACTED] business days for the new transfer to occur and I was depending on that balance transfer to have occurred by now like they said it would. Capital One ultimately cancelled my balance transfer anyway and insisted that it was the only thing they could do for me. Now I am left with a Capital One bank account that I do not plan to use as I had a terrible experience with them and a maxed out and over drafted Chase card debt. [REDACTED] ended up receiving the {$4000.00} check on [DATE] but Capital One cancelled it on [DATE] since they already cancelled the balance transfer. I have resubmitted a balance transfer request through Capital One on [DATE].

### 49. 17900602 · CA · 20251126 · 原 sheet 第 524 行

- 你的标注：`D?`
- 决定：n
- 理由：
- criterion 要改吗：

> An HVAC/plumbing company called [REDACTED] initiated a loan with me in [DATE] for installation of 1- large MiniSplit Air Conditioning Unit totaling about {$7800.00}. At the time of loan origination, this plumbing company did not disclose the fees associated with signing on for this loan or that the loan was offered through Wells Fargo Bank. Unbeknownst to me, at the time, I was signing up for a " same as cash loan ''. What this means essentially is that the entire loan was due to be paid in full before the end of 12 months. If the entire loan was not paid in full, interest would be due on the FULL amount of the loan ( even though close to half of the loan had already been paid ). I only became aware that this was the design of the loan by reading my monthly Wells Fargo statement. Of note, timely monthly payments were paid throughout the 12 months to Wells Fargo.
>
> I knew the due date was approaching for FULL payment of this loan on [DATE]. I initiated a balance transfer with [REDACTED] for the remaining balance owed on the loan on [DATE] ( {$4500.00} ). I spoke with [REDACTED] during the week to find out what was going on with the transfer and verify the correct address for Wells Fargo. I was informed by [REDACTED] that Wells Fargo does not accept [REDACTED] payments and " Wells Fargo has not yet cashed the balance transfer check. '' Later, this balance transfer was cancelled by [REDACTED] due to not being accepted by Wells Fargo.
>
> I also spoke with Wells Fargo on several occasions to clarity the proper address to send payment and what was happening with the balance transfer. During one of these calls, I inquired why Wells Fargo does not accept ACH transfers. I was then informed by one of Wells Fargo representative that they do accept ACH transfers. Why was the balance transfer with [REDACTED] delayed and then ultimately not accepted by Wells Fargo Bank?
>
> It seems to me this was done intentionally so that fees ( close to {$2200.00} ) could be added to my account balance owed. These fees were added overnight to my account. One day these fees were not on my Wells Fargo account balance and the next day they were there.
>
> I called and explained the situation regarding Wells Fargo 's lack of completing the [REDACTED] Balance transfer. The Wells Fargo representative stated that if the amount owed on the loan was paid within the next few days, the new fees and interest would be waived. I immediately initiated another balance transfer and cash out of my own bank account to settle the amount owed on the original loan. The entire remaining balance of this loan was paid by [DATE].
>
> Unfortunately, Wells Fargo refused to waive the fees added onto the loan. I escalated the call to their managerial team and a " case '' was opened. Throughout the month of [REDACTED], I have spoken several times with [REDACTED] ( escalated cases team ) at Wells Fargo regarding my case. " We don't see your calls to our Wells Fargo representative. You were speaking with our OTHER team. '' I was told the case was being reviewed and that they would review the calls. I would receive a call back from her or Wells Fargo by [DATE].
>
> I called and spoke with [REDACTED] on [DATE] as I had not heard any updates. She stated " the case is still being reviewed and I will call you when I know more. '' I did not hear anything from her and called again on [DATE]. She stated she had called me on [DATE] and [DATE]. No calls were ever received by me. While the case was being reviewed additional interest was added to the balance in the amount of about {$96.00}.
>
> I called again and spoke with [REDACTED] with the [REDACTED] with Wells Fargo on [DATE]. She stated " The case has been reviewed and {$1700.00} was waived from your account. You still owe a balance of about {$540.00}. '' I asked how Wells Fargo arrived at that number, since this money is additional fees added and why such a large amount of money would still be owed despite the remaining loan being paid in full on [DATE]. I also stated that this was Wells Fargo 's error in failing to notify me in any way that the [REDACTED] Balance Transfer would not be completed. The transfer was in fact delayed so long that it was cancelled by [REDACTED]. [REDACTED] stated, " You'll have to speak with [REDACTED], Wells Fargo was aware of the attempted balance transfer. '' Additionally, one of Wells Fargo 's representatives stated that if the balance was paid in full in the next few days, all fees would be waived. The remaining balance was paid by me over the course of a few days. Severals calls were made by me to Wells Fargo to notify them of my plans for new balance transfers and cash payments to settle the original account balance owed. {$540.00} still owed?
>
> I'm writing to notify the Consumer Financial Protection Bureau about Wells Fargo Bank 's tactics and delays to not complete a balance transfer in order to allow thousands of dollars on fees and interest to be added onto an original ( HVAC air conditioner ) loan. They should have done the right thing here, but unfortunately did not. I've spent a lot of my time, hours, on the phone with Wells Fargo trying to settle this error.
>
> Additionally, I want to also draw your attention to the predatory loan implementation of [REDACTED] in [REDACTED]. It was not communicated to me in any way at the time of loan origination about the nature of this loan being a " same as cash '' loan. Their sales person was in a hurry to get me to sign the [REDACTED] loan. He was on his cell phone 'with his boss ' most of the time and only provided me with the loan amount that I was authorized to receive, about {$7800.00}.
>
> I called and spoke with [REDACTED] at [REDACTED] & [REDACTED] on [DATE] about the Wells Fargo mess. He responded " That was a [REDACTED]. I'm the one who deals with financial issues. I've been doing this work for 10 years and we have never had a problem with this loan before. Oh, yes, we received a call from Wells Fargo recently regarding this loan, but we did not know why they were calling. We answered all of their questions about this loan. '' This was the first time I had a name for the loan given to me. A 'Same-As-Cash ' [REDACTED]. A predatory loan. Plain and simple. [REDACTED] stated he would notify the owner of the business about my concerns about how this loan was offered, but I have not yet received a call back from him.
